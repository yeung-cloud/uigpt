package top.uigpt.dto.home;

import java.util.List;

public record HomeDesignGenerationJobDto(
        Long id,
        Long projectId,
        String status,
        boolean cancelRequested,
        String createdAt,
        String updatedAt,
        List<HomeDesignGenerationItemDto> items) {}
