package top.uigpt.dto.home;

import java.util.List;

public record HomeGenerationRequest(
        List<Long> roomIds,
        boolean includeBirdsEye,
        String birdsEyeView,
        String imageSize,
        String aspectRatio) {}
