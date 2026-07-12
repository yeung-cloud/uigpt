package top.uigpt.dto.home;

import com.fasterxml.jackson.databind.JsonNode;

import java.math.BigDecimal;
import java.util.List;

public record HomeDesignProjectDetail(
        Long id,
        String name,
        JsonNode houseInfo,
        JsonNode globalConfig,
        boolean usePublicKnowledge,
        String createdAt,
        String updatedAt,
        List<HomeDesignFloorDto> floors,
        List<HomeDesignRoomDto> rooms) {

    public record HomeDesignFloorDto(
            Long id,
            int sortOrder,
            String name,
            BigDecimal ceilingHeight,
            JsonNode layout,
            String updatedAt) {}

    public record HomeDesignRoomDto(
            Long id,
            Long floorId,
            String name,
            String roomType,
            JsonNode polygon,
            JsonNode config,
            String specialRequirements,
            Long currentItemId,
            String updatedAt) {}
}
