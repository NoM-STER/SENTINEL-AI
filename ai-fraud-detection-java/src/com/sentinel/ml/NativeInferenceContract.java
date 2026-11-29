package com.sentinel.ml;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/**
 * Versioned contract constants and validation rules for SENTINEL Native ML inference.
 * Matches configs/native_feature_schema.yaml (v2.0.0) and docs/NATIVE_ML_INFERENCE_CONTRACT.md.
 */
public final class NativeInferenceContract {

    public static final String CONTRACT_VERSION = "1.0.0";
    public static final String SCHEMA_VERSION = "2.0.0";
    public static final String SCHEMA_NAME = "sentinel_native_features";
    public static final int FEATURE_COUNT = 9;

    public static final List<String> FEATURE_NAMES = Collections.unmodifiableList(Arrays.asList(
            "amount",
            "amount_zscore",
            "tx_velocity_60s",
            "is_vpn_tor",
            "device_trust_match",
            "impossible_travel_flag",
            "card_network_code",
            "utc_hour_of_day",
            "utc_day_of_week"
    ));

    // Valid ranges
    public static final double AMOUNT_MIN = 0.01;
    public static final double AMOUNT_MAX = 1000000.0;
    public static final double AMOUNT_ZSCORE_MIN = -5.0;
    public static final double AMOUNT_ZSCORE_MAX = 50.0;
    public static final double VELOCITY_60S_MIN = 1.0;
    public static final double VELOCITY_60S_MAX = 1000.0;
    public static final double HOUR_MIN = 0.0;
    public static final double HOUR_MAX = 23.0;
    public static final double DAY_MIN = 1.0;
    public static final double DAY_MAX = 7.0;

    // Error codes
    public static final String ERR_ADAPTER_DISABLED = "ERR_ADAPTER_DISABLED";
    public static final String ERR_CONTRACT_VERSION_MISMATCH = "ERR_CONTRACT_VERSION_MISMATCH";
    public static final String ERR_SCHEMA_VERSION_MISMATCH = "ERR_SCHEMA_VERSION_MISMATCH";
    public static final String ERR_INVALID_FEATURE_COUNT = "ERR_INVALID_FEATURE_COUNT";
    public static final String ERR_NON_FINITE_INPUT = "ERR_NON_FINITE_INPUT";
    public static final String ERR_INVALID_FEATURE_BOUNDS = "ERR_INVALID_FEATURE_BOUNDS";
    public static final String ERR_MODEL_UNAVAILABLE = "ERR_MODEL_UNAVAILABLE";
    public static final String ERR_TIMEOUT = "ERR_TIMEOUT";
    public static final String ERR_INFERENCE_FAILED = "ERR_INFERENCE_FAILED";
    public static final String ERR_INVALID_MODEL_OUTPUT = "ERR_INVALID_MODEL_OUTPUT";

    private NativeInferenceContract() {}
}
