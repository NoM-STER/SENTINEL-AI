package com.sentinel.ml;

import java.io.Serializable;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Thread-safe atomic metrics counters for Shadow-Mode execution observability.
 */
public class ShadowMetrics implements Serializable {
    private static final long serialVersionUID = 1L;

    private final AtomicLong totalShadowRequests = new AtomicLong(0);
    private final AtomicLong successfulPredictions = new AtomicLong(0);
    private final AtomicLong modelUnavailableCount = new AtomicLong(0);
    private final AtomicLong invalidResponsesCount = new AtomicLong(0);
    private final AtomicLong timeoutCount = new AtomicLong(0);
    private final AtomicLong backendErrorCount = new AtomicLong(0);
    private final AtomicLong disabledOrSkippedCount = new AtomicLong(0);
    private final AtomicLong killSwitchTriggeredCount = new AtomicLong(0);

    public void recordRequest() {
        totalShadowRequests.incrementAndGet();
    }

    public void recordSuccess() {
        successfulPredictions.incrementAndGet();
    }

    public void recordModelUnavailable() {
        modelUnavailableCount.incrementAndGet();
    }

    public void recordInvalidResponse() {
        invalidResponsesCount.incrementAndGet();
    }

    public void recordTimeout() {
        timeoutCount.incrementAndGet();
    }

    public void recordBackendError() {
        backendErrorCount.incrementAndGet();
    }

    public void recordDisabledOrSkipped() {
        disabledOrSkippedCount.incrementAndGet();
    }

    public void recordKillSwitchTriggered() {
        killSwitchTriggeredCount.incrementAndGet();
    }

    public long getTotalShadowRequests() { return totalShadowRequests.get(); }
    public long getSuccessfulPredictions() { return successfulPredictions.get(); }
    public long getModelUnavailableCount() { return modelUnavailableCount.get(); }
    public long getInvalidResponsesCount() { return invalidResponsesCount.get(); }
    public long getTimeoutCount() { return timeoutCount.get(); }
    public long getBackendErrorCount() { return backendErrorCount.get(); }
    public long getDisabledOrSkippedCount() { return disabledOrSkippedCount.get(); }
    public long getKillSwitchTriggeredCount() { return killSwitchTriggeredCount.get(); }

    public Snapshot getSnapshot() {
        return new Snapshot(
                totalShadowRequests.get(),
                successfulPredictions.get(),
                modelUnavailableCount.get(),
                invalidResponsesCount.get(),
                timeoutCount.get(),
                backendErrorCount.get(),
                disabledOrSkippedCount.get(),
                killSwitchTriggeredCount.get()
        );
    }

    public static class Snapshot implements Serializable {
        private static final long serialVersionUID = 1L;

        public final long totalRequests;
        public final long successes;
        public final long modelUnavailable;
        public final long invalidResponses;
        public final long timeouts;
        public final long backendErrors;
        public final long disabledOrSkipped;
        public final long killSwitchTriggered;

        public Snapshot(long totalRequests, long successes, long modelUnavailable,
                        long invalidResponses, long timeouts, long backendErrors,
                        long disabledOrSkipped, long killSwitchTriggered) {
            this.totalRequests = totalRequests;
            this.successes = successes;
            this.modelUnavailable = modelUnavailable;
            this.invalidResponses = invalidResponses;
            this.timeouts = timeouts;
            this.backendErrors = backendErrors;
            this.disabledOrSkipped = disabledOrSkipped;
            this.killSwitchTriggered = killSwitchTriggered;
        }

        @Override
        public String toString() {
            return "ShadowMetricsSnapshot{" +
                    "total=" + totalRequests +
                    ", successes=" + successes +
                    ", unavailable=" + modelUnavailable +
                    ", invalid=" + invalidResponses +
                    ", timeouts=" + timeouts +
                    ", errors=" + backendErrors +
                    ", skipped=" + disabledOrSkipped +
                    ", killSwitch=" + killSwitchTriggered +
                    '}';
        }
    }
}
