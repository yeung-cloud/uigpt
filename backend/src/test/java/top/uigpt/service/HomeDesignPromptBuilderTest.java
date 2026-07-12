package top.uigpt.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.junit.jupiter.api.Test;
import top.uigpt.dto.home.HomeDesignProjectDetail;
import top.uigpt.entity.HomeDesignGenerationItem;

import java.math.BigDecimal;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class HomeDesignPromptBuilderTest {

    private final ObjectMapper objectMapper = new ObjectMapper();
    private final HomeDesignPromptBuilder builder = new HomeDesignPromptBuilder(objectMapper);

    @Test
    void layoutPromptContainsOnlyStructuredProjectData() {
        ObjectNode layout = objectMapper.createObjectNode();
        layout.put("gridSize", 0.5);
        ArrayNode walls = layout.putArray("walls");
        walls.addObject().put("id", "w1").put("x1", 0).put("y1", 0).put("x2", 4).put("y2", 0);
        ArrayNode furniture = layout.putArray("furniture");
        furniture
                .addObject()
                .put("id", "f1")
                .put("roomId", 7)
                .put("locked", true)
                .put("name", "沙发");
        layout.putArray("doors");
        layout.putArray("windows");
        layout.putArray("stairs");

        ObjectNode polygon = objectMapper.createObjectNode();
        polygon.putArray("points").addObject().put("x", 0).put("y", 0);

        HomeDesignProjectDetail project =
                new HomeDesignProjectDetail(
                        1L,
                        "测试住宅",
                        objectMapper.createObjectNode().put("area", 120),
                        objectMapper.createObjectNode().put("style", "现代"),
                        true,
                        "2026-07-12T10:00:00",
                        "2026-07-12T10:00:00",
                        List.of(
                                new HomeDesignProjectDetail.HomeDesignFloorDto(
                                        2L, 0, "1F", new BigDecimal("2.80"), layout, "2026-07-12T10:00:00")),
                        List.of(
                                new HomeDesignProjectDetail.HomeDesignRoomDto(
                                        7L,
                                        2L,
                                        "客厅",
                                        "living",
                                        polygon,
                                        objectMapper.createObjectNode().put("flooring", "木地板"),
                                        "保持通透",
                                        null,
                                        "2026-07-12T10:00:00")));

        String prompt = builder.buildLayoutPrompt(project, "知识片段：开放式客厅常见布局");

        assertThat(prompt).doesNotContain("data:image");
        assertThat(prompt).doesNotContain("https://");
        assertThat(prompt).doesNotContain("http://");
        assertThat(prompt).contains("rooms", "walls", "lockedFurniture");
        assertThat(prompt).contains("客厅", "木地板", "开放式客厅");
        assertThat(prompt).contains("Do not modify walls");
    }

    @Test
    void renderPromptUsesTheRoomOwnFloorAsAnExactGeometryConstraint() {
        ObjectNode firstFloorLayout = objectMapper.createObjectNode();
        firstFloorLayout.put("floorMarker", "first-floor-only");
        firstFloorLayout.putArray("cells").addObject().put("x", 1).put("y", 1).put("roomId", 101);
        ObjectNode secondFloorLayout = objectMapper.createObjectNode();
        secondFloorLayout.put("floorMarker", "second-floor-only");
        secondFloorLayout.putArray("cells").addObject().put("x", 9).put("y", 9).put("roomId", 202);

        HomeDesignProjectDetail project = new HomeDesignProjectDetail(
                1L, "双层住宅", objectMapper.createObjectNode(), objectMapper.createObjectNode(), false,
                "", "",
                List.of(
                        new HomeDesignProjectDetail.HomeDesignFloorDto(11L, 0, "1F", null, firstFloorLayout, ""),
                        new HomeDesignProjectDetail.HomeDesignFloorDto(22L, 1, "2F", null, secondFloorLayout, "")),
                List.of(
                        new HomeDesignProjectDetail.HomeDesignRoomDto(101L, 11L, "客厅", "living", objectMapper.createObjectNode(), objectMapper.createObjectNode(), "", null, ""),
                        new HomeDesignProjectDetail.HomeDesignRoomDto(202L, 22L, "主卧", "bedroom", objectMapper.createObjectNode(), objectMapper.createObjectNode(), "床头使用暖光壁灯", null, ""),
                        new HomeDesignProjectDetail.HomeDesignRoomDto(203L, 22L, "未涂房间", "bedroom", objectMapper.createObjectNode(), objectMapper.createObjectNode(), "这个要求不应进入提示词", null, "")));
        HomeDesignGenerationItem item = new HomeDesignGenerationItem();
        item.setItemType("ROOM");
        item.setRoomId(202L);

        String prompt = builder.buildRenderPrompt(project, item);

        assertThat(prompt).contains("FLOOR PLAN IS A HARD GEOMETRY CONSTRAINT");
        assertThat(prompt).contains("Grid blueprint (x→right, y→down; .=not a room)", "All cells not present are not rooms");
        assertThat(prompt).contains("second-floor-only", "主卧", "床头使用暖光壁灯", "\"roomCount\":1");
        assertThat(prompt).contains("Every listed room's specialRequirements");
        assertThat(prompt).doesNotContain("first-floor-only", "客厅", "\"floorId\":11", "未涂房间", "这个要求不应进入提示词");
    }

    @Test
    void birdsEyeRenderPromptIncludesEveryFloorWithoutChangingTopology() {
        ObjectNode firstFloorLayout = objectMapper.createObjectNode().put("floorMarker", "one");
        ObjectNode secondFloorLayout = objectMapper.createObjectNode().put("floorMarker", "two");
        HomeDesignProjectDetail project = new HomeDesignProjectDetail(
                1L, "双层住宅", objectMapper.createObjectNode(), objectMapper.createObjectNode(), false,
                "", "",
                List.of(
                        new HomeDesignProjectDetail.HomeDesignFloorDto(11L, 0, "1F", null, firstFloorLayout, ""),
                        new HomeDesignProjectDetail.HomeDesignFloorDto(22L, 1, "2F", null, secondFloorLayout, "")),
                List.of());
        HomeDesignGenerationItem item = new HomeDesignGenerationItem();
        item.setItemType("BIRDS_EYE");
        item.setBirdsEyeView("DOLLHOUSE");

        String prompt = builder.buildRenderPrompt(project, item);

        assertThat(prompt).contains("one", "two", "DOLLHOUSE");
        assertThat(prompt).contains("Do not add, remove, move, merge, split, or reinterpret any room");
    }
}
