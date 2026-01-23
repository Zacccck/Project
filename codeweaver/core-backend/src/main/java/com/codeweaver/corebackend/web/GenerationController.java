package com.codeweaver.corebackend.web;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

import jakarta.validation.Valid;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.CrossOrigin;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.RestTemplate;

@RestController
@CrossOrigin(origins = "*")
@RequestMapping("/api")
public class GenerationController {
    private final RestTemplate restTemplate;
    private final String aiEngineUrl;

    public GenerationController(
            RestTemplateBuilder restTemplateBuilder,
            @Value("${ai.engine.url:http://ai-engine:8000}") String aiEngineUrl
    ) {
        this.restTemplate = restTemplateBuilder.build();
        this.aiEngineUrl = aiEngineUrl;
    }

    @PostMapping("/start")
    public ResponseEntity<StartResponse> start(@Valid @RequestBody StartRequest request) {
        String projectId = UUID.randomUUID().toString();
        Map<String, String> payload = new HashMap<>();
        payload.put("project_id", projectId);
        payload.put("prompt", request.prompt());

        restTemplate.postForEntity(aiEngineUrl + "/generate", payload, String.class);

        return ResponseEntity.ok(new StartResponse(projectId));
    }
}
