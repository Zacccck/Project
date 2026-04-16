package com.app;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/**
 * Main application class for the Counter application.
 * This Spring Boot application provides REST endpoints for counter operations.
 */
@SpringBootApplication
public class CounterApplication {
    
    public static void main(String[] args) {
        SpringApplication.run(CounterApplication.class, args);
    }
}