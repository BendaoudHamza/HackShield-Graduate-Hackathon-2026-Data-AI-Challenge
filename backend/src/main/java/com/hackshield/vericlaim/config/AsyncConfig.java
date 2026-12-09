package com.hackshield.vericlaim.config;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class AsyncConfig {

    /**
     * Specialist agents fan out in parallel. Virtual threads keep the orchestrator readable while
     * the agents are mostly I/O bound (file reads, optional HTTP vision calls).
     */
    @Bean(destroyMethod = "shutdown")
    public ExecutorService agentExecutor() {
        return Executors.newVirtualThreadPerTaskExecutor();
    }
}
