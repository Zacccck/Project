package com.codeweaver.corebackend.sse;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.IOException;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Manages SSE (Server-Sent Events) connections for real-time project updates.
 * Replaces the STOMP/SockJS WebSocket approach with simpler, more reliable SSE.
 *
 * <p>Benefits over WebSocket:</p>
 * <ul>
 *     <li>Works over standard HTTP — no special proxy configuration needed</li>
 *     <li>Built-in auto-reconnection in browsers (EventSource API)</li>
 *     <li>Simpler server-side code — no session management</li>
 *     <li>Better compatibility with load balancers and CDNs</li>
 * </ul>
 */
@Component
public class SseEmitterManager {

    private static final Logger log = LoggerFactory.getLogger(SseEmitterManager.class);

    /**
     * Map of projectId → list of active SSE emitters.
     * Multiple clients can subscribe to the same project.
     */
    private final Map<String, List<SseEmitter>> emitters = new ConcurrentHashMap<>();

    /**
     * Create a new SSE emitter for a project subscription.
     *
     * @param projectId the project to subscribe to
     * @param timeoutMs SSE connection timeout in milliseconds
     * @return configured SseEmitter
     */
    public SseEmitter createEmitter(String projectId, long timeoutMs) {
        SseEmitter emitter = new SseEmitter(timeoutMs);

        emitters.computeIfAbsent(projectId, k -> new CopyOnWriteArrayList<>()).add(emitter);

        // Clean up on completion, timeout, or error
        Runnable cleanup = () -> {
            List<SseEmitter> projectEmitters = emitters.get(projectId);
            if (projectEmitters != null) {
                projectEmitters.remove(emitter);
                if (projectEmitters.isEmpty()) {
                    emitters.remove(projectId);
                }
            }
            log.debug("SSE emitter removed for project {}. Active: {}", projectId,
                    projectEmitters != null ? projectEmitters.size() : 0);
        };

        emitter.onCompletion(cleanup);
        emitter.onTimeout(cleanup);
        emitter.onError(e -> {
            log.debug("SSE error for project {}: {}", projectId, e.getMessage());
            cleanup.run();
        });

        log.info("SSE emitter created for project {}. Active: {}",
                projectId, emitters.get(projectId).size());

        return emitter;
    }

    /**
     * Send an event to all SSE clients subscribed to a project.
     *
     * @param projectId the target project
     * @param data      JSON string payload
     */
    public void sendToProject(String projectId, String data) {
        List<SseEmitter> projectEmitters = emitters.get(projectId);
        if (projectEmitters == null || projectEmitters.isEmpty()) {
            return;
        }

        // Send to all connected clients, removing dead connections
        List<SseEmitter> deadEmitters = new java.util.ArrayList<>();

        for (SseEmitter emitter : projectEmitters) {
            try {
                emitter.send(SseEmitter.event()
                        .name("agent_update")
                        .data(data != null ? data : ""));
            } catch (IOException | IllegalStateException e) {
                log.debug("Failed to send SSE to project {}: {}", projectId, e.getMessage());
                deadEmitters.add(emitter);
            }
        }

        // Cleanup dead emitters
        if (!deadEmitters.isEmpty()) {
            projectEmitters.removeAll(deadEmitters);
            if (projectEmitters.isEmpty()) {
                emitters.remove(projectId);
            }
        }
    }

    /**
     * Get the number of active SSE connections for a project.
     */
    public int getActiveCount(String projectId) {
        List<SseEmitter> projectEmitters = emitters.get(projectId);
        return projectEmitters != null ? projectEmitters.size() : 0;
    }
}
