package top.uigpt.controller;

import com.fasterxml.jackson.databind.JsonNode;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;
import top.uigpt.dto.home.HomeDesignFloorPatch;
import top.uigpt.dto.home.HomeDesignGenerationItemDto;
import top.uigpt.dto.home.HomeDesignGenerationJobDto;
import top.uigpt.dto.home.HomeDesignProjectDetail;
import top.uigpt.dto.home.HomeDesignProjectPatch;
import top.uigpt.dto.home.HomeDesignProjectSummary;
import top.uigpt.dto.home.HomeDesignRoomPatch;
import top.uigpt.dto.home.HomeGenerationRequest;
import top.uigpt.dto.home.HomeLayoutProposal;
import top.uigpt.dto.home.HomeStrictEditRequest;
import top.uigpt.security.SecurityUtils;
import top.uigpt.service.HomeDesignAgentService;
import top.uigpt.service.HomeDesignGenerationService;
import top.uigpt.service.HomeDesignProjectService;
import top.uigpt.service.ObjectStorageService;

import java.io.IOException;
import java.io.OutputStream;
import java.util.List;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

import jakarta.servlet.http.HttpServletResponse;

@RestController
@RequestMapping("/api/home-design")
@RequiredArgsConstructor
public class HomeDesignController {

    private final HomeDesignProjectService projectService;
    private final HomeDesignAgentService agentService;
    private final HomeDesignGenerationService generationService;
    private final ObjectStorageService objectStorageService;

    @GetMapping("/projects")
    public List<HomeDesignProjectSummary> listProjects() {
        return projectService.listProjects(requireUser());
    }

    @PostMapping("/projects")
    public HomeDesignProjectDetail createProject(@Valid @RequestBody CreateProjectBody body) {
        return projectService.createProject(requireUser(), body.name());
    }

    @GetMapping("/projects/{projectId}")
    public HomeDesignProjectDetail getProject(@PathVariable long projectId) {
        return projectService.getProjectDetail(requireUser(), projectId);
    }

    @PatchMapping("/projects/{projectId}")
    public HomeDesignProjectDetail patchProject(
            @PathVariable long projectId, @RequestBody HomeDesignProjectPatch patch) {
        return projectService.patchProject(requireUser(), projectId, patch);
    }

    @PostMapping("/projects/{projectId}/floors")
    public HomeDesignProjectDetail addFloor(
            @PathVariable long projectId, @RequestBody(required = false) Map<String, String> body) {
        String name = body == null ? null : body.get("name");
        return projectService.addFloor(requireUser(), projectId, name);
    }

    @PatchMapping("/projects/{projectId}/floors/{floorId}")
    public HomeDesignProjectDetail patchFloor(
            @PathVariable long projectId,
            @PathVariable long floorId,
            @RequestBody HomeDesignFloorPatch patch) {
        return projectService.patchFloor(requireUser(), projectId, floorId, patch);
    }

    @DeleteMapping("/projects/{projectId}/floors/{floorId}")
    public HomeDesignProjectDetail deleteFloor(
            @PathVariable long projectId, @PathVariable long floorId) {
        return projectService.deleteFloor(requireUser(), projectId, floorId);
    }

    @PostMapping("/projects/{projectId}/floors/{floorId}/rooms")
    public HomeDesignProjectDetail createRoom(
            @PathVariable long projectId,
            @PathVariable long floorId,
            @RequestBody HomeDesignRoomPatch patch) {
        return projectService.upsertRoom(requireUser(), projectId, null, floorId, patch);
    }

    @PatchMapping("/projects/{projectId}/rooms/{roomId}")
    public HomeDesignProjectDetail patchRoom(
            @PathVariable long projectId,
            @PathVariable long roomId,
            @RequestBody HomeDesignRoomPatch patch) {
        String username = requireUser();
        var detail = projectService.getProjectDetail(username, projectId);
        Long floorId =
                detail.rooms().stream()
                        .filter(r -> r.id().equals(roomId))
                        .map(HomeDesignProjectDetail.HomeDesignRoomDto::floorId)
                        .findFirst()
                        .orElseThrow(
                                () -> new ResponseStatusException(HttpStatus.NOT_FOUND, "房间不存在"));
        return projectService.upsertRoom(username, projectId, roomId, floorId, patch);
    }

    @DeleteMapping("/projects/{projectId}/rooms/{roomId}")
    public HomeDesignProjectDetail deleteRoom(
            @PathVariable long projectId, @PathVariable long roomId) {
        return projectService.deleteRoom(requireUser(), projectId, roomId);
    }

    @PostMapping("/projects/{projectId}/layout-proposals")
    public HomeLayoutProposal proposeLayout(@PathVariable long projectId) {
        return agentService.proposeLayout(requireUser(), projectId);
    }

    @PostMapping("/projects/{projectId}/layout-proposals/apply")
    public HomeDesignProjectDetail applyLayout(
            @PathVariable long projectId, @RequestBody JsonNode body) {
        JsonNode patch = body != null && body.has("layoutPatch") ? body.get("layoutPatch") : body;
        return agentService.applyLayoutProposal(requireUser(), projectId, patch);
    }

    @PostMapping("/projects/{projectId}/generation-jobs")
    public HomeDesignGenerationJobDto submitGeneration(
            @PathVariable long projectId, @RequestBody HomeGenerationRequest request) {
        return generationService.submitGeneration(requireUser(), projectId, request);
    }

    @GetMapping("/projects/{projectId}/generation-jobs/{jobId}")
    public HomeDesignGenerationJobDto getGenerationJob(
            @PathVariable long projectId, @PathVariable long jobId) {
        return generationService.getJob(requireUser(), projectId, jobId);
    }

    @GetMapping("/projects/{projectId}/generation-jobs/active")
    public ResponseEntity<HomeDesignGenerationJobDto> getLatestActiveGenerationJob(
            @PathVariable long projectId) {
        HomeDesignGenerationJobDto job = generationService.getLatestActiveJob(requireUser(), projectId);
        return job == null ? ResponseEntity.noContent().build() : ResponseEntity.ok(job);
    }

    @PostMapping("/projects/{projectId}/generation-jobs/{jobId}/cancel")
    public HomeDesignGenerationJobDto cancelGeneration(
            @PathVariable long projectId, @PathVariable long jobId) {
        return generationService.cancelGeneration(requireUser(), projectId, jobId);
    }

    @PostMapping("/projects/{projectId}/generation-items/{itemId}/select")
    public HomeDesignGenerationJobDto selectCurrentItem(
            @PathVariable long projectId, @PathVariable long itemId) {
        return generationService.selectCurrentItem(requireUser(), projectId, itemId);
    }

    @GetMapping("/projects/{projectId}/generation-items")
    public List<HomeDesignGenerationItemDto> listGenerationItems(@PathVariable long projectId) {
        return generationService.listProjectItems(requireUser(), projectId);
    }

    @PostMapping("/projects/{projectId}/generation-items/{itemId}/strict-edit")
    public HomeDesignGenerationItemDto strictEditItem(
            @PathVariable long projectId,
            @PathVariable long itemId,
            @Valid @RequestBody HomeStrictEditRequest body) {
        return generationService.strictEditItem(
                requireUser(),
                projectId,
                itemId,
                body.prompt(),
                body.imageSize(),
                body.aspectRatio());
    }

    @GetMapping("/projects/{projectId}/download.zip")
    public void downloadZip(@PathVariable long projectId, HttpServletResponse response)
            throws IOException {
        String username = requireUser();
        response.setStatus(HttpServletResponse.SC_OK);
        response.setContentType("application/zip");
        response.setHeader(
                "Content-Disposition", "attachment; filename=\"home-design-" + projectId + ".zip\"");
        List<HomeDesignGenerationService.SelectedImage> selected =
                generationService.listSelectedImages(username, projectId);
        try (OutputStream out = response.getOutputStream();
                ZipOutputStream zip = new ZipOutputStream(out)) {
            int n = 0;
            for (HomeDesignGenerationService.SelectedImage img : selected) {
                byte[] bytes = objectStorageService.getObjectBytes(img.objectKey());
                if (bytes == null || bytes.length == 0) {
                    continue;
                }
                zip.putNextEntry(new ZipEntry(img.fileName()));
                zip.write(bytes);
                zip.closeEntry();
                n++;
            }
            if (n == 0) {
                zip.putNextEntry(new ZipEntry("README.txt"));
                zip.write("暂无已采用的生成图片。".getBytes(java.nio.charset.StandardCharsets.UTF_8));
                zip.closeEntry();
            }
        }
    }

    private String requireUser() {
        String u = SecurityUtils.currentUsernameOrNull();
        if (u == null || u.isBlank()) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录或令牌无效");
        }
        return u;
    }

    public record CreateProjectBody(@NotBlank @Size(max = 128) String name) {}
}
