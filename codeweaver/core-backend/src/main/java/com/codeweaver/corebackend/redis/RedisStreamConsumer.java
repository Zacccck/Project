package com.codeweaver.corebackend.redis;

import com.codeweaver.corebackend.sse.SseEmitterManager;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.connection.stream.MapRecord;
import org.springframework.data.redis.connection.stream.ReadOffset;
import org.springframework.data.redis.connection.stream.StreamOffset;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Polls Redis Streams for agent progress events and forwards them to SSE clients.
 *
 * <p>Replaces the old {@code RedisListener} which used Pub/Sub (fire-and-forget).
 * Redis Streams ensures messages are persistent and can be replayed if a client
 * reconnects.</p>
 *
 * <p>Uses polling instead of blocking reads to avoid tying up threads.
 * In production, consider using Spring Data Redis StreamMessageListenerContainer
 * with dedicated consumer groups.</p>
 */
@Component
public class RedisStreamConsumer {

    private static final Logger log = LoggerFactory.getLogger(RedisStreamConsumer.class);

    private final StringRedisTemplate redisTemplate;
    private final SseEmitterManager sseEmitterManager;

    /**
     * Tracks the last read message ID per project stream.
     * This allows us to resume reading from where we left off.
     */
    private final Map<String, String> lastReadIds = new ConcurrentHashMap<>();

    public RedisStreamConsumer(StringRedisTemplate redisTemplate, SseEmitterManager sseEmitterManager) {
        this.redisTemplate = redisTemplate;
        this.sseEmitterManager = sseEmitterManager;
    }

    /**
     * Register a project stream for consumption.
     * Called when an SSE client subscribes to a project.
     *
     * @param projectId the project to start consuming events for
     */
    public void startConsuming(String projectId) {
        lastReadIds.putIfAbsent("project:" + projectId, "0");
        log.info("Started consuming Redis Stream for project: {}", projectId);
    }

    /**
     * Stop consuming events for a project.
     * Called when the last SSE client for a project disconnects.
     *
     * @param projectId the project to stop consuming for
     */
    public void stopConsuming(String projectId) {
        lastReadIds.remove("project:" + projectId);
        log.info("Stopped consuming Redis Stream for project: {}", projectId);
    }

    /**
     * Poll all active project streams for new messages.
     * Runs every 500ms to provide near-real-time updates.
     */
    @SuppressWarnings({"unchecked", "null"})
    @Scheduled(fixedDelay = 500)
    public void pollStreams() {
        if (lastReadIds.isEmpty()) {
            return;
        }

        for (Map.Entry<String, String> entry : lastReadIds.entrySet()) {
            String streamKey = entry.getKey();
            String lastId = entry.getValue();

            try {
                List<MapRecord<String, Object, Object>> messages = redisTemplate
                        .opsForStream()
                        .read(StreamOffset.create(streamKey, ReadOffset.from(lastId)));

                if (messages != null && !messages.isEmpty()) {
                    for (MapRecord<String, Object, Object> message : messages) {
                        String messageId = message.getId().getValue();
                        Object data = message.getValue().get("data");

                        if (data != null) {
                            // Extract projectId from stream key
                            String projectId = streamKey.substring(streamKey.indexOf(':') + 1);
                            sseEmitterManager.sendToProject(projectId, data.toString());
                        }

                        // Update last read position
                        entry.setValue(messageId);
                    }
                }
            } catch (Exception e) {
                log.error("Error polling Redis Stream {}: {}", streamKey, e.getMessage());
            }
        }
    }
}
