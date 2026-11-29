package com.sentinel.ml;

/**
 * Status of a native ML inference evaluation.
 */
public enum InferenceStatus {
    SUCCESS,
    DISABLED,
    MODEL_UNAVAILABLE,
    INVALID_INPUT,
    INCOMPATIBLE_VERSION,
    TIMEOUT,
    INFERENCE_ERROR
}
