package com.app.service;

import org.springframework.stereotype.Service;

import java.util.concurrent.atomic.AtomicInteger;

/**
 * Service for counter operations.
 */
@Service
public class CounterService {

    private final AtomicInteger counter = new AtomicInteger(0);

    /**
     * Retrieves the current counter value.
     *
     * @return current counter value
     */
    public int getCurrentValue() {
        return counter.get();
    }

    /**
     * Increments the counter value by 1.
     *
     * @return updated counter value
     */
    public int increment() {
        return counter.incrementAndGet();
    }

    /**
     * Decrements the counter value by 1.
     *
     * @return updated counter value
     */
    public int decrement() {
        return counter.decrementAndGet();
    }
}
