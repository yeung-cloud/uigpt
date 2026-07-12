package top.uigpt.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import top.uigpt.dto.home.HomeDesignFloorPatch;
import top.uigpt.dto.home.HomeDesignProjectDetail;
import top.uigpt.dto.home.HomeDesignRoomPatch;
import top.uigpt.dto.home.HomeLayoutProposal;
import top.uigpt.entity.HomeDesignFloor;
import top.uigpt.entity.HomeDesignProject;
import top.uigpt.entity.HomeDesignRoom;
import top.uigpt.repository.HomeDesignFloorRepository;
import top.uigpt.repository.HomeDesignRoomRepository;

import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Set;

@Slf4j
@Service
@RequiredArgsConstructor
public class HomeDesignAgentService {

    private final HomeDesignProjectService projectService;
    private final HomeDesignPromptBuilder promptBuilder;
    private final HomeDesignFloorRepository floorRepository;
    private final HomeDesignRoomRepository roomRepository;
    private final ApiYiImageService apiYiImageService;
    private final RagService ragService;
    private final ObjectMapper objectMapper;

    @Transactional(readOnly = true)
    public HomeLayoutProposal proposeLayout(String username, long projectId) {
        HomeDesignProject project = projectService.requireProject(username, projectId);
        HomeDesignProjectDetail detail = projectService.getProjectDetail(username, projectId);
        String knowledge =
                ragService.retrieveKnowledgeBlockForUser(
                        username, project.isUsePublicKnowledge(), buildKnowledgeQuery(detail));
        String userPrompt = promptBuilder.buildLayoutPrompt(detail, knowledge);
        assertNoImagePayload(userPrompt);
        String raw = apiYiImageService.completeHomeDesignJson(promptBuilder.systemPrompt(), userPrompt);
        JsonNode root = parseJsonObject(raw);
        validateProposalShape(root);
        JsonNode explanation = root.path("explanation");
        ObjectNode layoutPatch = objectMapper.createObjectNode();
        copyIfPresent(root, layoutPatch, "doors");
        copyIfPresent(root, layoutPatch, "windows");
        copyIfPresent(root, layoutPatch, "stairs");
        copyIfPresent(root, layoutPatch, "furniture");
        copyIfPresent(root, layoutPatch, "roomConfigPatch");
        return new HomeLayoutProposal(explanation.isMissingNode() ? objectMapper.createObjectNode() : explanation, layoutPatch);
    }

    @Transactional
    public HomeDesignProjectDetail applyLayoutProposal(
            String username, long projectId, JsonNode layoutPatch) {
        projectService.requireProject(username, projectId);
        if (layoutPatch == null || layoutPatch.isNull() || !layoutPatch.isObject()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "layoutPatch 无效");
        }
        if (layoutPatch.has("walls") || layoutPatch.has("rooms") || layoutPatch.has("polygon")) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "不允许修改墙体或房间边界");
        }
        Set<Long> roomIds = new HashSet<>();
        for (HomeDesignRoom room : roomRepository.findAllByProjectIdOrderByIdAsc(projectId)) {
            roomIds.add(room.getId());
        }
        validateFurnitureRoomRefs(layoutPatch.path("furniture"), roomIds);

        List<HomeDesignFloor> floors =
                floorRepository.findAllByProjectIdOrderBySortOrderAsc(projectId);
        if (floors.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "项目尚无楼层");
        }
        // 首版：将门窗楼梯家具补丁合并进第一层（多层时可按 floorId 扩展）
        HomeDesignFloor target = floors.get(0);
        ObjectNode layout = readObject(target.getLayoutJson());
        mergeArrayField(layout, layoutPatch, "doors");
        mergeArrayField(layout, layoutPatch, "windows");
        mergeArrayField(layout, layoutPatch, "stairs");
        mergeFurniture(layout, layoutPatch.path("furniture"));
        projectService.patchFloor(
                username,
                projectId,
                target.getId(),
                new HomeDesignFloorPatch(null, null, layout));

        JsonNode roomPatches = layoutPatch.path("roomConfigPatch");
        if (roomPatches.isObject()) {
            Iterator<String> fieldNames = roomPatches.fieldNames();
            while (fieldNames.hasNext()) {
                String key = fieldNames.next();
                long roomId;
                try {
                    roomId = Long.parseLong(key);
                } catch (NumberFormatException e) {
                    throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "roomConfigPatch 键必须是房间 ID");
                }
                if (!roomIds.contains(roomId)) {
                    throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "房间不存在: " + roomId);
                }
                HomeDesignRoom room =
                        roomRepository
                                .findByIdAndProjectId(roomId, projectId)
                                .orElseThrow(
                                        () -> new ResponseStatusException(HttpStatus.NOT_FOUND, "房间不存在"));
                JsonNode cfgPatch = roomPatches.get(key);
                ObjectNode merged = readObject(room.getConfigJson());
                if (cfgPatch != null && cfgPatch.isObject()) {
                    cfgPatch.fields().forEachRemaining(e -> merged.set(e.getKey(), e.getValue()));
                }
                projectService.upsertRoom(
                        username,
                        projectId,
                        roomId,
                        room.getFloorId(),
                        new HomeDesignRoomPatch(null, null, null, merged, null));
            }
        }
        return projectService.getProjectDetail(username, projectId);
    }

    private static String buildKnowledgeQuery(HomeDesignProjectDetail detail) {
        StringBuilder sb = new StringBuilder();
        sb.append(detail.name()).append(' ');
        for (HomeDesignProjectDetail.HomeDesignRoomDto room : detail.rooms()) {
            sb.append(room.name()).append(' ');
            if (room.specialRequirements() != null) {
                sb.append(room.specialRequirements()).append(' ');
            }
        }
        return sb.toString().strip();
    }

    private void assertNoImagePayload(String prompt) {
        String lower = prompt.toLowerCase(Locale.ROOT);
        if (lower.contains("data:image") || lower.contains("https://") || lower.contains("http://")) {
            throw new ResponseStatusException(HttpStatus.INTERNAL_SERVER_ERROR, "布局提示词含非法图片内容");
        }
    }

    private JsonNode parseJsonObject(String raw) {
        String s = raw == null ? "" : raw.strip();
        if (s.startsWith("```")) {
            int start = s.indexOf('{');
            int end = s.lastIndexOf('}');
            if (start >= 0 && end > start) {
                s = s.substring(start, end + 1);
            }
        }
        try {
            JsonNode node = objectMapper.readTree(s);
            if (node == null || !node.isObject()) {
                throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "布局模型未返回 JSON 对象");
            }
            return node;
        } catch (ResponseStatusException e) {
            throw e;
        } catch (Exception e) {
            log.warn("解析布局 JSON 失败: {}", e.toString());
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "布局模型返回无法解析");
        }
    }

    private void validateProposalShape(JsonNode root) {
        Iterator<String> names = root.fieldNames();
        while (names.hasNext()) {
            String n = names.next();
            switch (n) {
                case "explanation", "doors", "windows", "stairs", "furniture", "roomConfigPatch" -> {
                    // ok
                }
                case "walls", "rooms", "polygon" -> throw new ResponseStatusException(
                        HttpStatus.BAD_GATEWAY, "模型试图修改墙体或房间边界");
                default -> log.warn("忽略布局提案未知字段: {}", n);
            }
        }
    }

    private void validateFurnitureRoomRefs(JsonNode furniture, Set<Long> roomIds) {
        if (furniture == null || furniture.isNull() || !furniture.isArray()) {
            return;
        }
        for (JsonNode item : furniture) {
            if (!item.has("roomId")) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "家具缺少 roomId");
            }
            long roomId = item.path("roomId").asLong(-1);
            if (!roomIds.contains(roomId)) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "家具房间不存在: " + roomId);
            }
        }
    }

    private void mergeArrayField(ObjectNode layout, JsonNode patch, String field) {
        JsonNode incoming = patch.path(field);
        if (!incoming.isArray()) {
            return;
        }
        layout.set(field, incoming.deepCopy());
    }

    private void mergeFurniture(ObjectNode layout, JsonNode incoming) {
        if (incoming == null || !incoming.isArray()) {
            return;
        }
        ArrayNode existing =
                layout.path("furniture").isArray()
                        ? (ArrayNode) layout.path("furniture").deepCopy()
                        : objectMapper.createArrayNode();
        ArrayNode kept = objectMapper.createArrayNode();
        for (JsonNode item : existing) {
            if (item.path("locked").asBoolean(false)) {
                kept.add(item);
            }
        }
        for (JsonNode item : incoming) {
            if (item.path("locked").asBoolean(false)) {
                continue;
            }
            kept.add(item.deepCopy());
        }
        layout.set("furniture", kept);
    }

    private ObjectNode readObject(String raw) {
        if (raw == null || raw.isBlank()) {
            return objectMapper.createObjectNode();
        }
        try {
            JsonNode n = objectMapper.readTree(raw);
            return n != null && n.isObject() ? (ObjectNode) n : objectMapper.createObjectNode();
        } catch (Exception e) {
            return objectMapper.createObjectNode();
        }
    }

    private static void copyIfPresent(JsonNode root, ObjectNode target, String field) {
        if (root.has(field) && !root.get(field).isNull()) {
            target.set(field, root.get(field));
        }
    }
}
