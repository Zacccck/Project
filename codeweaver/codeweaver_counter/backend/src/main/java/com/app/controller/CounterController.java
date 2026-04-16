package com.app.controller;

import com.app.service.CounterService;
import com.app.dto.CounterResponse;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

/**
 * REST controller for counter operations.
 * Provides endpoints to get, increment, and decrement counter values.
 */
@RestController
@RequestMapping("/api/counter")
@RequiredArgsConstructor
@Slf4j
@CrossOrigin(origins = "*")
public class CounterController {

    private final CounterService counterService;

    /**
     * Retrieves the current counter value.
     *
     * @return ResponseEntity containing the current counter value
     */
    @GetMapping
    public ResponseEntity<CounterResponse> getCounter() {
        log.info("Getting current counter value");
        int currentValue = counterService.getCurrentValue();
        CounterResponse response = CounterResponse.builder()
                .value(currentValue)
                .message("Counter value retrieved successfully")
                .build();
        return ResponseEntity.ok(response);
    }

    /**
     * Increments the counter value by 1.
     *
     * @return ResponseEntity containing the updated counter value
     */
    @PostMapping("/increment")
    public ResponseEntity<CounterResponse> incrementCounter() {
        log.info("Incrementing counter");
        int newValue = counterService.increment();
        CounterResponse response = CounterResponse.builder()
                .value(newValue)
                .message("Counter incremented successfully")
                .build();
        return ResponseEntity.ok(response);
    }

    /**
     * Decrements the counter value by 1.
     *
     * @return ResponseEntity containing the updated counter value
     */
    @PostMapping("/decrement")
    public ResponseEntity<CounterResponse> decrementCounter() {
        log.info("Decrementing counter");
        int newValue = counterService.decrement();
        CounterResponse response = CounterResponse.builder()
                .value(newValue)
                .message("Counter decremented successfully")
                .build();
        return ResponseEntity.ok(response);
    }
}