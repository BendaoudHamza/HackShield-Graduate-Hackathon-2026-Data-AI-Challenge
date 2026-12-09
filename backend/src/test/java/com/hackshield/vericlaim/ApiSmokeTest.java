package com.hackshield.vericlaim;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

/**
 * HTTP contract the frontend consumes. Asserts the field names the review portal binds to, so a
 * rename cannot quietly break the UI.
 */
@SpringBootTest
@AutoConfigureMockMvc
class ApiSmokeTest {

    @Autowired
    private MockMvc mockMvc;

    @Test
    @DisplayName("A synthetic case can be run and its decision fetched with the documented field names")
    void runsAndExposesADecision() throws Exception {
        mockMvc.perform(post("/api/claims/synthetic/CLM-SYN-001/run"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.claim_id").value("CLM-SYN-001"))
                .andExpect(jsonPath("$.decision.decision").value("covered"))
                .andExpect(jsonPath("$.decision.route").value("automatic"));

        mockMvc.perform(get("/api/claims/CLM-SYN-001/decision"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.claim_id").value("CLM-SYN-001"))
                .andExpect(jsonPath("$.eligible_amount_eur").value(1550))
                .andExpect(jsonPath("$.fraud_score").exists())
                .andExpect(jsonPath("$.fraud_risk").value("low"))
                .andExpect(jsonPath("$.citations").isArray())
                .andExpect(jsonPath("$.confidence").exists())
                .andExpect(jsonPath("$.needs_human_review").value(false))
                .andExpect(jsonPath("$.explanation").isNotEmpty())
                .andExpect(jsonPath("$.letter_draft").isNotEmpty());
    }

    @Test
    @DisplayName("The EvidenceStore endpoint returns a contract-shaped document")
    void exposesTheEvidenceStore() throws Exception {
        mockMvc.perform(post("/api/claims/synthetic/CLM-SYN-003/run")).andExpect(status().isOk());

        mockMvc.perform(get("/api/claims/CLM-SYN-003/evidence-store"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.claim_id").value("CLM-SYN-003"))
                .andExpect(jsonPath("$.domain").value("auto"))
                .andExpect(jsonPath("$.evidences").isArray())
                .andExpect(jsonPath("$.evidences[0].evidence_id").exists())
                .andExpect(jsonPath("$.evidences[0].source_type").exists())
                .andExpect(jsonPath("$.fraud.score").exists())
                .andExpect(jsonPath("$.fraud.signals").isArray())
                .andExpect(jsonPath("$.consistency.status").value("inconsistent"));
    }

    @Test
    @DisplayName("The trace exposes every orchestration step")
    void exposesTheTrace() throws Exception {
        mockMvc.perform(post("/api/claims/synthetic/CLM-SYN-001/run")).andExpect(status().isOk());

        mockMvc.perform(get("/api/claims/CLM-SYN-001/trace"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.claim_id").value("CLM-SYN-001"))
                .andExpect(jsonPath("$.steps").isArray())
                .andExpect(jsonPath("$.total_duration_ms").exists())
                .andExpect(jsonPath("$.estimated_cost_eur").exists())
                .andExpect(jsonPath("$.steps[0].step").exists());
    }

    @Test
    @DisplayName("The review queue holds the routed claims and accepts a reviewer's verdict")
    void supportsHumanReview() throws Exception {
        mockMvc.perform(post("/api/claims/synthetic/run-all")).andExpect(status().isOk());

        mockMvc.perform(get("/api/review/queue"))
                .andExpect(status().isOk())
                // CLM-SYN-003 carries the highest fraud score, so it sorts first.
                .andExpect(jsonPath("$[0].claim_id").value("CLM-SYN-003"));

        mockMvc.perform(post("/api/review/CLM-SYN-003")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"decision\":\"not_covered\",\"reviewer\":\"gestionnaire-1\","
                                + "\"rationale\":\"Contradictions confirmees apres contact assure.\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.claim_id").value("CLM-SYN-003"))
                .andExpect(jsonPath("$.human_decision").value("not_covered"))
                .andExpect(jsonPath("$.machine_decision").value("undetermined"))
                .andExpect(jsonPath("$.agrees_with_machine").value(false));
    }

    @Test
    @DisplayName("Metrics, the rule book and the system description are all inspectable")
    void exposesMetricsAndSelfDescription() throws Exception {
        mockMvc.perform(post("/api/claims/synthetic/run-all")).andExpect(status().isOk());

        mockMvc.perform(get("/api/metrics"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.claims_processed").exists())
                .andExpect(jsonPath("$.p95_latency_ms").exists())
                .andExpect(jsonPath("$.citation_validity_rate").value(1.0))
                .andExpect(jsonPath("$.decisions_without_valid_citation").value(0))
                .andExpect(jsonPath("$.estimated_cost_per_claim_eur").exists());

        mockMvc.perform(get("/api/fraud/rules"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].id").exists())
                .andExpect(jsonPath("$[0].weight").exists());

        mockMvc.perform(get("/api/contract/clauses"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].clause_id").value("C-01"));

        mockMvc.perform(get("/api/system"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.agents").isArray())
                .andExpect(jsonPath("$.damage_analyzer").exists())
                .andExpect(jsonPath("$.evidence_store_schema").exists());
    }

    @Test
    @DisplayName("An unknown claim yields 404 and a malformed body yields invalid_input")
    void reportsErrorsInTheDocumentedVocabulary() throws Exception {
        mockMvc.perform(get("/api/claims/CLM-DOES-NOT-EXIST/decision"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error_state").value("not_found"));

        mockMvc.perform(post("/api/claims")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{ this is not json "))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error_state").value("invalid_input"));
    }

    @Test
    @DisplayName("The evaluation endpoint returns the full measured report")
    void runsTheEvaluation() throws Exception {
        mockMvc.perform(post("/api/evaluation/run").param("write_artefacts", "false"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.case_count").value(4))
                .andExpect(jsonPath("$.decision_accuracy").value(1.0))
                .andExpect(jsonPath("$.route_accuracy").value(1.0))
                .andExpect(jsonPath("$.human_review_rate").value(0.5))
                .andExpect(jsonPath("$.fraud_confusion_matrix.true_positives").value(1))
                .andExpect(jsonPath("$.cases").isArray());
    }
}
