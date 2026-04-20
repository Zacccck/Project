package com.app.controller;

import com.app.service.CounterService;
import com.app.dto.CounterResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

/**
 * REST controller for counter operations.
 * Provides endpoints to get, increment, and decrement counter values.
 */
@RestController
@RequestMapping("/api/counter")
@CrossOrigin(origins = "*")
public class CounterController {

    private static final Logger log = LoggerFactory.getLogger(CounterController.class);

    private final CounterService counterService;

    public CounterController(CounterService counterService) {
        this.counterService = counterService;
    }

    /**
     * Retrieves the current counter value.
     *
     * @return ResponseEntity containing the current counter value
     */
    @GetMapping
    public ResponseEntity<CounterResponse> getCounter() {
        log.info("Getting current counter value");
        int currentValue = counterService.getCurrentValue();
        CounterResponse response = new CounterResponse(currentValue, "Counter value retrieved successfully");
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
        CounterResponse response = new CounterResponse(newValue, "Counter incremented successfully");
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
        CounterResponse response = new CounterResponse(newValue, "Counter decremented successfully");
        return ResponseEntity.ok(response);
    }
}