package com.hackshield.vericlaim.evaluation;

/**
 * Fraud-detection confusion matrix.
 *
 * <p>The positive class is "the organisers expect this file to be escalated as a fraud risk". The
 * prediction is positive when the pipeline routed the file to fraud review. With four cases these
 * figures are illustrative, not statistically meaningful, and the report says so.
 */
public record ConfusionMatrix(
        int truePositives,
        int falsePositives,
        int trueNegatives,
        int falseNegatives) {

    public double precision() {
        int predicted = truePositives + falsePositives;
        return predicted == 0 ? 1.0 : round((double) truePositives / predicted);
    }

    public double recall() {
        int actual = truePositives + falseNegatives;
        return actual == 0 ? 1.0 : round((double) truePositives / actual);
    }

    public double f1() {
        double precision = precision();
        double recall = recall();
        return precision + recall == 0.0 ? 0.0 : round(2 * precision * recall / (precision + recall));
    }

    public int total() {
        return truePositives + falsePositives + trueNegatives + falseNegatives;
    }

    public double accuracy() {
        return total() == 0 ? 1.0 : round((double) (truePositives + trueNegatives) / total());
    }

    private static double round(double value) {
        return Math.round(value * 1000.0) / 1000.0;
    }
}
