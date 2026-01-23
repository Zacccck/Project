package com.codeweaver.corebackend.redis;

import java.nio.charset.StandardCharsets;

import org.springframework.data.redis.connection.Message;
import org.springframework.data.redis.connection.MessageListener;
import org.springframework.messaging.simp.SimpMessagingTemplate;
import org.springframework.stereotype.Component;

@Component
public class RedisListener implements MessageListener {
    private final SimpMessagingTemplate messagingTemplate;

    public RedisListener(SimpMessagingTemplate messagingTemplate) {
        this.messagingTemplate = messagingTemplate;
    }

    @Override
    public void onMessage(Message message, byte[] pattern) {
        String channel = new String(message.getChannel(), StandardCharsets.UTF_8);
        String payload = new String(message.getBody(), StandardCharsets.UTF_8);
        int separator = channel.indexOf(':');
        if (separator < 0 || separator >= channel.length() - 1) {
            return;
        }
        String projectId = channel.substring(separator + 1);
        messagingTemplate.convertAndSend("/topic/progress/" + projectId, payload);
    }
}
