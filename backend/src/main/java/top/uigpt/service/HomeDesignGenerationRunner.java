package top.uigpt.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import top.uigpt.config.AsyncConfig;
import top.uigpt.dto.home.HomeDesignProjectDetail;
import top.uigpt.entity.HomeDesignGenerationItem;
import top.uigpt.entity.HomeDesignGenerationJob;
import top.uigpt.imagestudio.orchestration.ImageToolExecutor;
import top.uigpt.repository.HomeDesignGenerationItemRepository;
import top.uigpt.repository.HomeDesignGenerationJobRepository;
import top.uigpt.repository.UserRepository;

import java.io.ByteArrayInputStream;
import java.util.List;
import java.util.Locale;
import java.util.Optional;

@Slf4j
@Service
@RequiredArgsConstructor
public class HomeDesignGenerationRunner {

    private final HomeDesignGenerationJobRepository jobRepository;
    private final HomeDesignGenerationItemRepository itemRepository;
    private final HomeDesignProjectService projectService;
    private final UserRepository userRepository;
    private final PointsService pointsService;
    private final ImageToolExecutor imageToolExecutor;
    private final ObjectStorageService objectStorageService;
    private final RagService ragService;
    private final ObjectMapper objectMapper;

    @Async(AsyncConfig.HOME_DESIGN_GENERATION_EXECUTOR)
    public void runJob(long jobId) {
        Optional<HomeDesignGenerationJob> opt = jobRepository.findById(jobId);
        if (opt.isEmpty()) {
            log.warn("全屋生成任务 {} 不存在，跳过（可能事务尚未提交或已删除）", jobId);
            return;
        }
        HomeDesignGenerationJob job = opt.get();
        job.setStatus("RUNNING");
        jobRepository.save(job);
        List<HomeDesignGenerationItem> items = itemRepository.findAllByJobIdOrderByIdAsc(jobId);
        if (items.isEmpty()) {
            log.warn("全屋生成任务 {} 无生成项，直接结束", jobId);
            finalizeJob(jobId);
            return;
        }
        for (HomeDesignGenerationItem item : items) {
            processItem(jobId, item.getId());
        }
        finalizeJob(jobId);
    }

    @Transactional
    protected void processItem(long jobId, long itemId) {
        HomeDesignGenerationJob job = jobRepository.findById(jobId).orElse(null);
        HomeDesignGenerationItem item = itemRepository.findById(itemId).orElse(null);
        if (job == null || item == null) {
            return;
        }
        if (!"QUEUED".equals(item.getStatus())) {
            return;
        }
        if (job.isCancelRequested()) {
            item.setStatus("CANCELLED");
            itemRepository.save(item);
            pointsService.refund(job.getUserId(), item.getPointsCost(), "home_design_generation_cancel");
            return;
        }
        item.setStatus("RUNNING");
        itemRepository.save(item);

        String imageSize = "2K";
        String aspect = "16:9";
        try {
            if (job.getRequestJson() != null) {
                JsonNode req = objectMapper.readTree(job.getRequestJson());
                if (req.path("imageSize").isTextual()) {
                    imageSize = req.path("imageSize").asText("2K");
                }
                if (req.path("aspectRatio").isTextual()) {
                    aspect = req.path("aspectRatio").asText("16:9");
                }
            }
        } catch (Exception ignored) {
            // keep defaults
        }

        try {
            String username =
                    userRepository
                            .findById(job.getUserId())
                            .map(u -> u.getUsername())
                            .orElse(null);
            HomeDesignProjectDetail detail =
                    username == null
                            ? null
                            : projectService.getProjectDetail(username, job.getProjectId());
            String prompt = buildItemPrompt(detail, item, username);
            byte[] bytes = imageToolExecutor.nanoBananaTextToImage(prompt, aspect, imageSize);
            if (bytes == null || bytes.length == 0) {
                throw new IllegalStateException("生成结果为空");
            }
            // 若任务已请求取消：已发起上游可完成，但不设为当前采用
            job = jobRepository.findById(jobId).orElse(job);
            String mime = sniffImageMime(bytes);
            String ext = extensionForMime(mime);
            String key =
                    objectStorageService.putStudioObject(
                            job.getUserId(),
                            ext,
                            new ByteArrayInputStream(bytes),
                            bytes.length,
                            mime);
            String url = objectStorageService.browserReadableUrl(key);
            item.setObjectKey(key);
            item.setImageUrl(url);
            item.setMimeType(mime);
            item.setStatus("SUCCEEDED");
            item.setErrorMessage(null);
            if (!job.isCancelRequested() && item.getRoomId() != null) {
                // 默认不自动设为当前；用户显式选择
                item.setSelectedCurrent(false);
            }
            itemRepository.save(item);
        } catch (Exception e) {
            log.warn("全屋生成项 {} 失败: {}", itemId, e.toString());
            item.setStatus("FAILED");
            String msg = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
            item.setErrorMessage(msg.length() > 1000 ? msg.substring(0, 1000) : msg);
            itemRepository.save(item);
            pointsService.refund(job.getUserId(), item.getPointsCost(), "home_design_generation_failed");
        }
    }

    @Transactional
    protected void finalizeJob(long jobId) {
        HomeDesignGenerationJob job = jobRepository.findById(jobId).orElse(null);
        if (job == null) {
            return;
        }
        List<HomeDesignGenerationItem> items = itemRepository.findAllByJobIdOrderByIdAsc(jobId);
        boolean anyRunning =
                items.stream().anyMatch(i -> "QUEUED".equals(i.getStatus()) || "RUNNING".equals(i.getStatus()));
        if (anyRunning) {
            return;
        }
        boolean anySuccess = items.stream().anyMatch(i -> "SUCCEEDED".equals(i.getStatus()));
        boolean allCancelled = items.stream().allMatch(i -> "CANCELLED".equals(i.getStatus()));
        boolean anyFailed = items.stream().anyMatch(i -> "FAILED".equals(i.getStatus()));
        if (allCancelled) {
            job.setStatus("CANCELLED");
        } else if (anySuccess && !anyFailed) {
            job.setStatus("SUCCEEDED");
        } else if (anySuccess) {
            job.setStatus("SUCCEEDED");
        } else if (anyFailed) {
            job.setStatus("FAILED");
        } else {
            job.setStatus("CANCELLED");
        }
        jobRepository.save(job);
    }

    private String buildItemPrompt(
            HomeDesignProjectDetail detail, HomeDesignGenerationItem item, String username) {
        StringBuilder sb = new StringBuilder();
        sb.append("Photorealistic interior design render. ");
        if (detail != null) {
            sb.append("Project: ").append(detail.name()).append(". ");
            if ("BIRDS_EYE".equals(item.getItemType())) {
                sb.append("Birds-eye view type: ")
                        .append(item.getBirdsEyeView() == null ? "DOLLHOUSE" : item.getBirdsEyeView())
                        .append(". Show the whole home layout across floors as a controlled dollhouse/overview. ");
                for (HomeDesignProjectDetail.HomeDesignFloorDto floor : detail.floors()) {
                    sb.append("Floor ").append(floor.name()).append(" layout: ").append(floor.layout()).append(". ");
                }
            } else if (item.getRoomId() != null) {
                detail.rooms().stream()
                        .filter(r -> r.id().equals(item.getRoomId()))
                        .findFirst()
                        .ifPresent(
                                room -> {
                                    sb.append("Room: ").append(room.name()).append(". ");
                                    sb.append("Type: ").append(room.roomType()).append(". ");
                                    sb.append("Polygon: ").append(room.polygon()).append(". ");
                                    sb.append("Config: ").append(room.config()).append(". ");
                                    if (room.specialRequirements() != null) {
                                        sb.append("Special: ").append(room.specialRequirements()).append(". ");
                                    }
                                });
                detail.floors().stream()
                        .findFirst()
                        .ifPresent(f -> sb.append("Floor layout: ").append(f.layout()).append(". "));
            }
            sb.append("Global config: ").append(detail.globalConfig()).append(". ");
        }
        if (username != null && detail != null) {
            String knowledge =
                    ragService.retrieveKnowledgeBlockForUser(
                            username, detail.usePublicKnowledge(), sb.toString());
            if (knowledge != null && !knowledge.isBlank()) {
                sb.append('\n').append(knowledge);
            }
        }
        return sb.toString();
    }

    private static String sniffImageMime(byte[] bytes) {
        if (bytes != null && bytes.length >= 3
                && (bytes[0] & 0xFF) == 0xFF
                && (bytes[1] & 0xFF) == 0xD8) {
            return "image/jpeg";
        }
        if (bytes != null
                && bytes.length >= 12
                && bytes[0] == 'R'
                && bytes[1] == 'I'
                && bytes[2] == 'F'
                && bytes[3] == 'F'
                && bytes[8] == 'W'
                && bytes[9] == 'E'
                && bytes[10] == 'B'
                && bytes[11] == 'P') {
            return "image/webp";
        }
        return "image/png";
    }

    private static String extensionForMime(String mime) {
        String m = mime == null ? "" : mime.toLowerCase(Locale.ROOT);
        if (m.contains("jpeg") || m.contains("jpg")) {
            return "jpg";
        }
        if (m.contains("webp")) {
            return "webp";
        }
        return "png";
    }
}
