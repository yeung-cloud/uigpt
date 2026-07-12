package top.uigpt.dto.home;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record HomeStrictEditRequest(
        @NotBlank @Size(max = 4000) String prompt, String imageSize, String aspectRatio) {}
