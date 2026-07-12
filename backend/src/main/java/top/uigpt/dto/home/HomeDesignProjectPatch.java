package top.uigpt.dto.home;

import com.fasterxml.jackson.databind.JsonNode;

public record HomeDesignProjectPatch(
        String projectName, JsonNode houseInfo, JsonNode globalConfig, Boolean usePublicKnowledge) {}
