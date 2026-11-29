package com.sentinel.ml;

/**
 * Pluggable backend engine interface for executing native model inference.
 * (e.g. In-process ONNX Runtime session, microservice client, or Mock test backend).
 */
public interface NativeMLBackend {
    String getModelId();
    String getModelVersion();
    boolean isAvailable();
    NativeInferenceResponse execute(NativeInferenceRequest request) throws Exception;
}
