package com.sentinel.ml;

import com.sentinel.model.Transaction;
import com.sentinel.model.UserProfile;

import java.time.Instant;
import java.time.ZoneOffset;
import java.time.ZonedDateTime;
import java.util.Locale;

/**
 * Deterministic, leak-free feature extraction from Java domain entities.
 * Maps Transaction and UserProfile to the 9-element native feature vector.
 * Invariants strictly adhere to configs/native_feature_schema.yaml.
 */
public final class NativeFeatureExtractor {

    private NativeFeatureExtractor() {}

    /**
     * Extracts the 9 native features into a float array.
     * Order:
     * 0: amount
     * 1: amount_zscore
     * 2: tx_velocity_60s
     * 3: is_vpn_tor
     * 4: device_trust_match
     * 5: impossible_travel_flag
     * 6: card_network_code
     * 7: utc_hour_of_day
     * 8: utc_day_of_week
     */
    public static float[] extractFeatures(Transaction tx, UserProfile profile, int rollingVelocity60s) {
        if (tx == null) {
            throw new IllegalArgumentException("Transaction cannot be null");
        }

        float[] features = new float[NativeInferenceContract.FEATURE_COUNT];

        // 0. amount
        features[0] = (float) tx.getAmount();

        // 1. amount_zscore: (amount - mean) / max(10.0, stdDev)
        if (profile != null && profile.getTransactionCount() > 0) {
            double mean = profile.getHistoricalAverageAmount();
            double stdDev = Math.max(10.0, profile.getStandardDeviation());
            double z = (tx.getAmount() - mean) / stdDev;
            // Clamp to contract range [-5.0, 50.0]
            features[1] = (float) Math.max(-5.0, Math.min(50.0, z));
        } else {
            features[1] = 0.0f; // Default cold start
        }

        // 2. tx_velocity_60s
        features[2] = (float) Math.max(1, rollingVelocity60s);

        // 3. is_vpn_tor
        features[3] = tx.isVpnOrTor() ? 1.0f : 0.0f;

        // 4. device_trust_match: 1.0 trusted, 0.0 unrecognized, -1.0 unseasoned/null
        String deviceHash = tx.getDeviceHash();
        if (deviceHash == null || deviceHash.equals("DEV_UNASSIGNED") || profile == null || profile.getTrustedDeviceHash() == null) {
            features[4] = -1.0f;
        } else if (deviceHash.equalsIgnoreCase(profile.getTrustedDeviceHash())) {
            features[4] = 1.0f;
        } else {
            features[4] = 0.0f;
        }

        // 5. impossible_travel_flag
        if (profile != null && profile.getLastSeenLocation() != null && tx.getLocation() != null) {
            String prevLoc = profile.getLastSeenLocation();
            String currLoc = tx.getLocation();
            if (!prevLoc.equalsIgnoreCase(currLoc)) {
                long elapsedMinutes = (tx.getTimestamp() - profile.getLastSeenTimestamp()) / (1000 * 60);
                if (elapsedMinutes >= 0 && elapsedMinutes < 30) {
                    features[5] = 1.0f;
                } else {
                    features[5] = 0.0f;
                }
            } else {
                features[5] = 0.0f;
            }
        } else {
            features[5] = 0.0f;
        }

        // 6. card_network_code: 1 Visa, 2 Mastercard, 3 Amex, 4 Discover, 0 Other
        features[6] = (float) parseCardNetworkCode(tx.getCardMasked());

        // 7 & 8: utc_hour_of_day & utc_day_of_week
        ZonedDateTime utcDateTime = Instant.ofEpochMilli(tx.getTimestamp()).atZone(ZoneOffset.UTC);
        features[7] = (float) utcDateTime.getHour(); // 0 to 23
        features[8] = (float) utcDateTime.getDayOfWeek().getValue(); // 1 (Monday) to 7 (Sunday)

        return features;
    }

    public static int parseCardNetworkCode(String cardMasked) {
        if (cardMasked == null) return 0;
        String lower = cardMasked.trim().toLowerCase(Locale.ROOT);
        if (lower.contains("visa")) return 1;
        if (lower.contains("mastercard") || lower.contains("mc")) return 2;
        if (lower.contains("amex") || lower.contains("american express")) return 3;
        if (lower.contains("discover")) return 4;
        return 0;
    }
}
