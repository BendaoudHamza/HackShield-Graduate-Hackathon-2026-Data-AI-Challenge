package com.hackshield.vericlaim.config;

import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class OpenApiConfig {

    @Bean
    public OpenAPI veriClaimOpenApi() {
        return new OpenAPI().info(new Info()
                .title("VeriClaim API")
                .version("1.0.0")
                .description("Explainable and traceable arbitration of automobile insurance claims."));
    }
}
