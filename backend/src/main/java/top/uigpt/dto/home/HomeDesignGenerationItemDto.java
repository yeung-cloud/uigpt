package top.uigpt.dto.home;

public record HomeDesignGenerationItemDto(
        Long id,
        Long roomId,
        Long sourceItemId,
        String itemType,
        String status,
        int progressPercent,
        int pointsCost,
        String errorMessage,
        String imageUrl,
        String mimeType,
        boolean selectedCurrent,
        String birdsEyeView) {}
