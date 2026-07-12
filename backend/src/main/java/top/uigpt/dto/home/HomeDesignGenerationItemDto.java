package top.uigpt.dto.home;

public record HomeDesignGenerationItemDto(
        Long id,
        Long roomId,
        String itemType,
        String status,
        int pointsCost,
        String errorMessage,
        String imageUrl,
        String mimeType,
        boolean selectedCurrent,
        String birdsEyeView) {}
