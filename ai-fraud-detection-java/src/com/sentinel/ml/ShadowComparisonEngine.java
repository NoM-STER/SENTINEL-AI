package com.sentinel.ml;

import java.io.Serializable;
import java.util.*;

/**
 * Offline Comparison Engine for Shadow ML vs. Live Rule Heuristics.
 *
 * Strict Methodological Safeguards:
 * 1. Distinguishes model predictions from live rule decisions.
 * 2. Never classifies a disagreement as a "model error" or "rule error" without independently verified ground truth.
 * 3. Strictly blocks computing precision, recall, ROC-AUC, or calibration metrics from unverified outcomes.
 * 4. Preserves transactionId joins for future post-settlement label reconciliation.
 */
public class ShadowComparisonEngine {

    public static final double DEFAULT_SHADOW_ALERT_THRESHOLD = 0.55;

    /**
     * Aggregated summary of divergence between live rule verdicts and shadow model predictions.
     */
    public static class DisagreementSummary implements Serializable {
        private static final long serialVersionUID = 1L;

        public final int totalCompared;
        public final int bothApproved;
        public final int bothFlagged;
        public final int modelFlagsRuleApproves;
        public final int ruleFlagsModelApproves;
        public final int modelUnavailableOrSkipped;

        public DisagreementSummary(int totalCompared, int bothApproved, int bothFlagged,
                                   int modelFlagsRuleApproves, int ruleFlagsModelApproves,
                                   int modelUnavailableOrSkipped) {
            this.totalCompared = totalCompared;
            this.bothApproved = bothApproved;
            this.bothFlagged = bothFlagged;
            this.modelFlagsRuleApproves = modelFlagsRuleApproves;
            this.ruleFlagsModelApproves = ruleFlagsModelApproves;
            this.modelUnavailableOrSkipped = modelUnavailableOrSkipped;
        }

        public double getDivergenceRate() {
            int scoreable = bothApproved + bothFlagged + modelFlagsRuleApproves + ruleFlagsModelApproves;
            if (scoreable == 0) return 0.0;
            return (double) (modelFlagsRuleApproves + ruleFlagsModelApproves) / scoreable;
        }

        @Override
        public String toString() {
            return "DisagreementSummary{" +
                    "total=" + totalCompared +
                    ", bothApproved=" + bothApproved +
                    ", bothFlagged=" + bothFlagged +
                    ", modelFlagsRuleApproves=" + modelFlagsRuleApproves +
                    ", ruleFlagsModelApproves=" + ruleFlagsModelApproves +
                    ", unavailableOrSkipped=" + modelUnavailableOrSkipped +
                    ", divergenceRate=" + String.format("%.2f%%", getDivergenceRate() * 100.0) +
                    '}';
        }
    }

    /**
     * Compares a collection of shadow events against live verdicts without making wrongful accuracy claims.
     */
    public static DisagreementSummary compareDistributions(Collection<ShadowInferenceEvent> events,
                                                           double shadowAlertThreshold) {
        if (events == null || events.isEmpty()) {
            return new DisagreementSummary(0, 0, 0, 0, 0, 0);
        }

        int total = 0;
        int bothApproved = 0;
        int bothFlagged = 0;
        int modelFlagsRuleApproves = 0;
        int ruleFlagsModelApproves = 0;
        int unavailableOrSkipped = 0;

        for (ShadowInferenceEvent event : events) {
            total++;
            if (!event.isPredictionAvailable()) {
                unavailableOrSkipped++;
                continue;
            }

            boolean ruleFlagged = !"APPROVED".equalsIgnoreCase(event.getLiveVerdict());
            boolean modelFlagged = event.getFraudRiskScore() >= shadowAlertThreshold;

            if (ruleFlagged && modelFlagged) {
                bothFlagged++;
            } else if (!ruleFlagged && !modelFlagged) {
                bothApproved++;
            } else if (!ruleFlagged && modelFlagged) {
                modelFlagsRuleApproves++;
            } else {
                ruleFlagsModelApproves++;
            }
        }

        return new DisagreementSummary(total, bothApproved, bothFlagged,
                modelFlagsRuleApproves, ruleFlagsModelApproves, unavailableOrSkipped);
    }

    /**
     * Guardrail: Enforces that supervised metrics (Precision, Recall, ROC-AUC) CANNOT be computed
     * without independent, corroborated ground-truth labels.
     *
     * @throws IllegalStateException when attempted on unverified data.
     */
    public static void assertVerifiedGroundTruthRequired(boolean hasIndependentVerifiedLabels) {
        if (!hasIndependentVerifiedLabels) {
            throw new IllegalStateException(
                    "UNVERIFIED EVALUATION BLOCKED: Precision, recall, ROC-AUC, and calibration metrics cannot be computed " +
                    "against uncorroborated analyst overrides, heuristic verdicts, or unverified live outcomes. " +
                    "Phase 11 verified-label admission criteria (>= 250 verified frauds, >= 2,500 matured legit) must be satisfied first."
            );
        }
    }
}
