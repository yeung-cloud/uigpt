package top.uigpt.dto.home;

import com.fasterxml.jackson.databind.JsonNode;

public record HomeLayoutProposal(JsonNode explanation, JsonNode layoutPatch) {}
