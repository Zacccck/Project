package com.codeweaver.corebackend.web;

import com.codeweaver.corebackend.redis.RedisStreamConsumer;
import com.codeweaver.corebackend.sse.SseEmitterManager;
import jakarta.validation.Valid;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.client.RestTemplate;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

/**
 * Main REST controller for CodeWeaver v2.
 *
 * <p>Changes from v1:</p>
 * <ul>
 *     <li>New SSE endpoint ({@code /api/stream/{projectId}}) replaces STOMP WebSocket</li>
 *     <li>RedisStreamConsumer integration for persistent message delivery</li>
 *     <li>Cleaner error handling</li>
 * </ul>
 */
@RestController
@CrossOrigin(origins = "*")
@RequestMapping("/api")
public class GenerationController {

    private static final Logger log = LoggerFactory.getLogger(GenerationController.class);

    /**
     * SSE connection timeout: 30 minutes (for long-running generation).
     */
    private static final long SSE_TIMEOUT_MS = 30 * 60 * 1000L;

    private final RestTemplate restTemplate;
    private final String aiEngineUrl;
    private final SseEmitterManager sseEmitterManager;
    private final RedisStreamConsumer redisStreamConsumer;

    public GenerationController(
            RestTemplateBuilder restTemplateBuilder,
            @Value("${ai.engine.url:http://ai-engine:8000}") String aiEngineUrl,
            SseEmitterManager sseEmitterManager,
            RedisStreamConsumer redisStreamConsumer
    ) {
        this.restTemplate = restTemplateBuilder.build();
        this.aiEngineUrl = aiEngineUrl;
        this.sseEmitterManager = sseEmitterManager;
        this.redisStreamConsumer = redisStreamConsumer;
    }

    /**
     * Start a new code generation project.
     * Generates a unique project ID, triggers the AI Engine, and returns
     * the project ID for SSE subscription.
     */
    @PostMapping("/start")
    public ResponseEntity<StartResponse> start(@Valid @RequestBody StartRequest request) {
        String projectId = UUID.randomUUID().toString();
        log.info("Starting generation for project {} with prompt: {}",
                projectId, request.prompt().substring(0, Math.min(50, request.prompt().length())));

        Map<String, String> payload = new HashMap<>();
        payload.put("project_id", projectId);
        payload.put("prompt", request.prompt());

        try {
            restTemplate.postForEntity(aiEngineUrl + "/generate", payload, String.class);
        } catch (Exception e) {
            log.error("Failed to start AI Engine for project {}: {}", projectId, e.getMessage());
            return ResponseEntity.internalServerError()
                    .body(new StartResponse(projectId, "error", e.getMessage()));
        }

        return ResponseEntity.ok(new StartResponse(projectId, "started", null));
    }

    /**
     * SSE endpoint: Subscribe to real-time agent progress for a project.
     *
     * <p>Replaces the STOMP/SockJS WebSocket approach. Clients use the browser's
     * native {@code EventSource} API which is simpler and supports auto-reconnection.</p>
     *
     * <p>Usage (JavaScript):</p>
     * <pre>
     *   const source = new EventSource('/api/stream/' + projectId);
     *   source.addEventListener('agent_update', (e) => {
     *       const data = JSON.parse(e.data);
     *       console.log(data.agent, data.message);
     *   });
     * </pre>
     */
    @GetMapping(value = "/stream/{projectId}", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter streamProject(@PathVariable String projectId) {
        log.info("SSE client connected for project: {}", projectId);

        // Create SSE emitter
        SseEmitter emitter = sseEmitterManager.createEmitter(projectId, SSE_TIMEOUT_MS);

        // Start consuming Redis Stream events for this project
        redisStreamConsumer.startConsuming(projectId);

        // Clean up Redis consumer when SSE disconnects
        emitter.onCompletion(() -> {
            if (sseEmitterManager.getActiveCount(projectId) == 0) {
                redisStreamConsumer.stopConsuming(projectId);
            }
        });

        return emitter;
    }

    /**
     * Approve or reject the PM's generated plan (Human-in-the-Loop).
     *
     * <p>After the PM agent generates a plan, the LangGraph workflow pauses
     * and waits for user input. This endpoint proxies the user's decision
     * to the AI Engine, which resumes the graph execution.</p>
     *
     * @param projectId The project to approve/reject
     * @param body Must contain "action" ("approve"/"reject") and optional "feedback"
     */
    @PostMapping("/approve/{projectId}")
    public ResponseEntity<Map<String, Object>> approvePlan(
            @PathVariable String projectId,
            @RequestBody Map<String, String> body
    ) {
        log.info("Plan {} for project: {}", body.getOrDefault("action", "approve"), projectId);

        try {
            var response = restTemplate.postForEntity(
                    aiEngineUrl + "/approve/" + projectId,
                    body,
                    Map.class
            );
            return ResponseEntity.ok(Map.of(
                    "status", "forwarded",
                    "projectId", projectId,
                    "action", body.getOrDefault("action", "approve")
            ));
        } catch (Exception e) {
            log.error("Failed to forward approval for project {}: {}", projectId, e.getMessage());
            return ResponseEntity.internalServerError()
                    .body(Map.of("error", e.getMessage()));
        }
    }
}
