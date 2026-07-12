package top.uigpt.service;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class ApiYiImageServiceTest {

    @Test
    void detectsApiYiImageFormatValidationFailureForOneFallbackRetry() {
        assertThat(
                        ApiYiImageService.isUnsupportedNanoBananaImageFormat(
                                "Invalid value at 'generation_config.response_format.image.aspect_ratio'"))
                .isTrue();
        assertThat(ApiYiImageService.isUnsupportedNanoBananaImageFormat("rate limit exceeded"))
                .isFalse();
    }
}
