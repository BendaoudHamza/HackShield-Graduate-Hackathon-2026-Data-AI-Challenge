package com.hackshield.vericlaim;

import com.hackshield.vericlaim.config.VeriClaimProperties;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.EnableConfigurationProperties;

@SpringBootApplication
@EnableConfigurationProperties(VeriClaimProperties.class)
public class VeriClaimApplication {

    public static void main(String[] args) {
        SpringApplication.run(VeriClaimApplication.class, args);
    }
}
