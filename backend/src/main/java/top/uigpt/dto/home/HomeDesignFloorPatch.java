package top.uigpt.dto.home;

import com.fasterxml.jackson.databind.JsonNode;

import java.math.BigDecimal;

public record HomeDesignFloorPatch(String name, BigDecimal ceilingHeight, JsonNode layout) {}
