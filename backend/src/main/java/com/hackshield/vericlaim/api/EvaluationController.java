package com.hackshield.vericlaim.api;

import com.hackshield.vericlaim.evaluation.EvaluationReport;
import com.hackshield.vericlaim.evaluation.EvaluationService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** Runs the measured evaluation over the supplied synthetic cases. */
@RestController
@RequestMapping("/api/evaluation")
@Tag(name = "Evaluation", description = "Protocole de mesure sur les cas synthetiques fournis")
public class EvaluationController {

    private final EvaluationService evaluationService;

    public EvaluationController(EvaluationService evaluationService) {
        this.evaluationService = evaluationService;
    }

    @PostMapping("/run")
    @Operation(summary = "Execute les quatre cas et renvoie toutes les metriques demandees")
    public EvaluationReport run(
            @RequestParam(name = "write_artefacts", defaultValue = "true") boolean writeArtefacts) {
        return evaluationService.run(writeArtefacts);
    }
}
