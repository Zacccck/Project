package com.codeweaver.corebackend.config;

import com.codeweaver.corebackend.sse.SseEmitterManager;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.data.redis.connection.RedisConnectionFactory;
import org.springframework.data.redis.connection.stream.MapRecord;
import org.springframework.data.redis.connection.stream.ReadOffset;
import org.springframework.data.redis.connection.stream.StreamOffset;
import org.springframework.data.redis.stream.StreamListener;
import org.springframework.data.redis.stream.StreamMessageListenerContainer;
import org.springframework.data.redis.stream.Subscription;

import java.time.Duration;

/**
 * Redis Streams configuration.
 * Replaces the old Pub/Sub approach with Streams for persistent, replayable messages.
 *
 * <p>Key improvements over Pub/Sub:</p>
 * <ul>
 *     <li>Messages are persisted — no data loss if consumer is offline</li>
 *     <li>Supports consumer groups for future multi-instance deployments</li>
 *     <li>Messages can be replayed from any point in time</li>
 * </ul>
 */
@Configuration
public class RedisStreamConfig {

    private static final Logger log = LoggerFactory.getLogger(RedisStreamConfig.class);

    /**
     * Creates the Redis Stream listener that forwards events to SSE clients.
     */
    @Bean
    public StreamListener<String, MapRecord<String, String, String>> streamListener(
            SseEmitterManager sseEmitterManager
    ) {
        return message -> {
            String streamKey = message.getStream();
            String data = message.getValue().get("data");

            // Extract projectId from stream key "project:{id}"
            int separator = streamKey.indexOf(':');
            if (separator < 0 || separator >= streamKey.length() - 1) {
                return;
            }
            String projectId = streamKey.substring(separator + 1);

            log.debug("Redis Stream event for project {}: {}", projectId, data);

            // Forward to all SSE clients subscribed to this project
            sseEmitterManager.sendToProject(projectId, data);
        };
    }

    /**
     * Container that manages Redis Stream subscriptions.
     * Listens to all "project:*" streams using pattern subscription.
     *
     * <p>Note: Spring Data Redis StreamMessageListenerContainer doesn't
     * natively support pattern-based stream subscriptions. The AI Engine
     * publishes to specific "project:{id}" streams, and we subscribe dynamically
     * when SSE clients connect (see SseEmitterManager).</p>
     */
    @Bean
    public StreamMessageListenerContainer<String, MapRecord<String, String, String>> streamListenerContainer(
            RedisConnectionFactory connectionFactory
    ) {
        var options = StreamMessageListenerContainer
                .StreamMessageListenerContainerOptions
                .builder()
                .pollTimeout(Duration.ofSeconds(2))
                .build();

        var container = StreamMessageListenerContainer.create(connectionFactory, options);
        container.start();
        return container;
    }
}
