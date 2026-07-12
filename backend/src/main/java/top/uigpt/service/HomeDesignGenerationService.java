package top.uigpt.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import top.uigpt.billing.ImageGenerationPointCosts;
import top.uigpt.dto.home.HomeDesignGenerationItemDto;
import top.uigpt.dto.home.HomeDesignGenerationJobDto;
import top.uigpt.dto.home.HomeGenerationRequest;
import top.uigpt.entity.HomeDesignGenerationItem;
import top.uigpt.entity.HomeDesignGenerationJob;
import top.uigpt.entity.HomeDesignProject;
import top.uigpt.entity.HomeDesignRoom;
import top.uigpt.entity.User;
import top.uigpt.imagestudio.orchestration.ImageToolExecutor;
import top.uigpt.repository.HomeDesignGenerationItemRepository;
import top.uigpt.repository.HomeDesignGenerationJobRepository;
import top.uigpt.repository.HomeDesignRoomRepository;
import top.uigpt.repository.UserRepository;
import top.uigpt.service.ApiYiImageService.NanoBananaInlineImage;

import java.io.ByteArrayInputStream;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;

import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

@Slf4j
@Service
@RequiredArgsConstructor
public class HomeDesignGenerationService {

    private static final DateTimeFormatter ISO_LDT = DateTimeFormatter.ISO_LOCAL_DATE_TIME;

    private final HomeDesignProjectService projectService;
    private final HomeDesignRoomRepository roomRepository;
    private final HomeDesignGenerationJobRepository jobRepository;
    private final HomeDesignGenerationItemRepository itemRepository;
    private final UserRepository userRepository;
    private final PointsService pointsService;
    private final HomeDesignGenerationRunner generationRunner;
    private final ObjectStorageService objectStorageService;
    private final ImageToolExecutor imageToolExecutor;
    private final ObjectMapper objectMapper = new ObjectMapper();

    @Transactional
    public HomeDesignGenerationJobDto submitGeneration(
            String username, long projectId, HomeGenerationRequest request) {
        if (!objectStorageService.isReady()) {
            throw new ResponseStatusException(
                    HttpStatus.SERVICE_UNAVAILABLE,
                    objectStorageService.getUnavailableReason() != null
                            ? objectStorageService.getUnavailableReason()
                            : "对象存储未就绪");
        }
        User user = requireUser(username);
        HomeDesignProject project = projectService.requireProject(username, projectId);
        if (request == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        LinkedHashSet<Long> roomIds = new LinkedHashSet<>();
        if (request.roomIds() != null) {
            for (Long id : request.roomIds()) {
                if (id != null) {
                    roomIds.add(id);
                }
            }
        }
        List<HomeDesignRoom> rooms =
                roomIds.isEmpty()
                        ? List.of()
                        : roomRepository.findAllByProjectIdAndIdIn(projectId, roomIds);
        if (rooms.size() != roomIds.size()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "存在不属于本项目的房间");
        }
        if (rooms.isEmpty() && !request.includeBirdsEye()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请至少选择一个房间或鸟瞰图");
        }

        String imageSize = blankOr(request.imageSize(), "2K");
        String aspect = blankOr(request.aspectRatio(), "16:9");
        int unitCost = ImageGenerationPointCosts.forNanoBananaImageSize(imageSize);
        int itemCount = rooms.size() + (request.includeBirdsEye() ? 1 : 0);

        ObjectNode reqJson = objectMapper.createObjectNode();
        reqJson.put("imageSize", imageSize);
        reqJson.put("aspectRatio", aspect);
        reqJson.put("includeBirdsEye", request.includeBirdsEye());
        reqJson.put("birdsEyeView", blankOr(request.birdsEyeView(), "DOLLHOUSE"));

        HomeDesignGenerationJob job = new HomeDesignGenerationJob();
        job.setProjectId(project.getId());
        job.setUserId(user.getId());
        job.setStatus("QUEUED");
        job.setCancelRequested(false);
        try {
            job.setRequestJson(objectMapper.writeValueAsString(reqJson));
        } catch (Exception e) {
            job.setRequestJson("{}");
        }
        job = jobRepository.save(job);

        List<HomeDesignGenerationItem> items = new ArrayList<>();
        for (HomeDesignRoom room : rooms) {
            HomeDesignGenerationItem item = new HomeDesignGenerationItem();
            item.setJobId(job.getId());
            item.setRoomId(room.getId());
            item.setItemType("ROOM");
            item.setStatus("QUEUED");
            item.setPointsCost(unitCost);
            items.add(itemRepository.save(item));
        }
        if (request.includeBirdsEye()) {
            HomeDesignGenerationItem item = new HomeDesignGenerationItem();
            item.setJobId(job.getId());
            item.setRoomId(null);
            item.setItemType("BIRDS_EYE");
            item.setStatus("QUEUED");
            item.setPointsCost(unitCost);
            item.setBirdsEyeView(blankOr(request.birdsEyeView(), "DOLLHOUSE").toUpperCase(Locale.ROOT));
            items.add(itemRepository.save(item));
        }

        pointsService.assertAndDeduct(user.getId(), unitCost * itemCount, "home_design_generation");
        scheduleRunJobAfterCommit(job.getId());
        return toDto(job, items);
    }

    /** 必须在提交事务之后再触发异步执行，否则异步线程可能读不到尚未提交的 job/items。 */
    void scheduleRunJobAfterCommit(long jobId) {
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(
                    new TransactionSynchronization() {
                        @Override
                        public void afterCommit() {
                            generationRunner.runJob(jobId);
                        }
                    });
            return;
        }
        generationRunner.runJob(jobId);
    }

    @Transactional(readOnly = true)
    public HomeDesignGenerationJobDto getJob(String username, long projectId, long jobId) {
        projectService.requireProject(username, projectId);
        HomeDesignGenerationJob job =
                jobRepository
                        .findByIdAndProjectId(jobId, projectId)
                        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "任务不存在"));
        List<HomeDesignGenerationItem> items = itemRepository.findAllByJobIdOrderByIdAsc(jobId);
        return toDto(job, items);
    }

    @Transactional(readOnly = true)
    public HomeDesignGenerationJobDto getLatestActiveJob(String username, long projectId) {
        projectService.requireProject(username, projectId);
        return jobRepository
                .findFirstByProjectIdAndStatusInOrderByCreatedAtDesc(
                        projectId, List.of("QUEUED", "RUNNING"))
                .map(job -> toDto(job, itemRepository.findAllByJobIdOrderByIdAsc(job.getId())))
                .orElse(null);
    }

    @Transactional
    public HomeDesignGenerationJobDto cancelGeneration(String username, long projectId, long jobId) {
        User user = requireUser(username);
        projectService.requireProject(username, projectId);
        HomeDesignGenerationJob job =
                jobRepository
                        .findByIdAndProjectId(jobId, projectId)
                        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "任务不存在"));
        job.setCancelRequested(true);
        List<HomeDesignGenerationItem> items = itemRepository.findAllByJobIdOrderByIdAsc(jobId);
        int refund = 0;
        for (HomeDesignGenerationItem item : items) {
            if ("QUEUED".equals(item.getStatus())) {
                item.setStatus("CANCELLED");
                itemRepository.save(item);
                refund += item.getPointsCost();
            }
        }
        if (refund > 0) {
            pointsService.refund(user.getId(), refund, "home_design_generation_cancel");
        }
        boolean anyActive =
                items.stream()
                        .anyMatch(
                                i ->
                                        "QUEUED".equals(i.getStatus())
                                                || "RUNNING".equals(i.getStatus()));
        if (!anyActive) {
            job.setStatus("CANCELLED");
        }
        jobRepository.save(job);
        return toDto(job, itemRepository.findAllByJobIdOrderByIdAsc(jobId));
    }

    @Transactional
    public HomeDesignGenerationJobDto selectCurrentItem(
            String username, long projectId, long itemId) {
        projectService.requireProject(username, projectId);
        HomeDesignGenerationItem item =
                itemRepository
                        .findById(itemId)
                        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "结果不存在"));
        HomeDesignGenerationJob job =
                jobRepository
                        .findByIdAndProjectId(item.getJobId(), projectId)
                        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "任务不存在"));
        if (!"SUCCEEDED".equals(item.getStatus()) || item.getImageUrl() == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "仅成功项可设为当前采用版本");
        }
        if (item.getRoomId() != null) {
            List<HomeDesignGenerationItem> previous =
                    itemRepository.findAllByRoomIdAndSelectedCurrentTrue(item.getRoomId());
            for (HomeDesignGenerationItem p : previous) {
                p.setSelectedCurrent(false);
                itemRepository.save(p);
            }
            HomeDesignRoom room =
                    roomRepository
                            .findByIdAndProjectId(item.getRoomId(), projectId)
                            .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "房间不存在"));
            room.setCurrentItemId(item.getId());
            roomRepository.save(room);
        }
        item.setSelectedCurrent(true);
        itemRepository.save(item);
        return toDto(job, itemRepository.findAllByJobIdOrderByIdAsc(job.getId()));
    }

    @Transactional(readOnly = true)
    public List<HomeDesignGenerationItemDto> listProjectItems(String username, long projectId) {
        projectService.requireProject(username, projectId);
        List<HomeDesignGenerationItemDto> out = new ArrayList<>();
        for (HomeDesignGenerationJob job :
                jobRepository.findAllByProjectIdOrderByCreatedAtDesc(projectId)) {
            for (HomeDesignGenerationItem item :
                    itemRepository.findAllByJobIdOrderByIdAsc(job.getId())) {
                out.add(toItemDto(item));
            }
        }
        return out;
    }

    /**
     * 基于已成功生成图做单图严格保真编辑；新图加入历史且不自动设为当前采用，也不反写房间配置。
     */
    @Transactional
    public HomeDesignGenerationItemDto strictEditItem(
            String username,
            long projectId,
            long itemId,
            String prompt,
            String imageSize,
            String aspectRatio) {
        if (!objectStorageService.isReady()) {
            throw new ResponseStatusException(
                    HttpStatus.SERVICE_UNAVAILABLE,
                    objectStorageService.getUnavailableReason() != null
                            ? objectStorageService.getUnavailableReason()
                            : "对象存储未就绪");
        }
        User user = requireUser(username);
        projectService.requireProject(username, projectId);
        String instruction = prompt == null ? "" : prompt.strip();
        if (instruction.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请填写编辑说明");
        }
        HomeDesignGenerationItem source =
                itemRepository
                        .findById(itemId)
                        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "生成项不存在"));
        jobRepository
                .findByIdAndProjectId(source.getJobId(), projectId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "生成项不存在"));
        if (!"SUCCEEDED".equals(source.getStatus())
                || source.getObjectKey() == null
                || source.getObjectKey().isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "仅可对成功出图结果做严格保真编辑");
        }
        byte[] sourceBytes = objectStorageService.getObjectBytes(source.getObjectKey());
        if (sourceBytes == null || sourceBytes.length == 0) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "原图不可用");
        }

        String size = blankOr(imageSize, "2K");
        String aspect = blankOr(aspectRatio, "16:9");
        int cost = ImageGenerationPointCosts.forNanoBananaImageSize(size);
        pointsService.assertAndDeduct(user.getId(), cost, "home_design_strict_edit");

        HomeDesignGenerationJob editJob = new HomeDesignGenerationJob();
        editJob.setProjectId(projectId);
        editJob.setUserId(user.getId());
        editJob.setStatus("RUNNING");
        editJob.setCancelRequested(false);
        try {
            ObjectNode reqJson = objectMapper.createObjectNode();
            reqJson.put("imageSize", size);
            reqJson.put("aspectRatio", aspect);
            reqJson.put("sourceItemId", source.getId());
            reqJson.put("strictEdit", true);
            editJob.setRequestJson(objectMapper.writeValueAsString(reqJson));
        } catch (Exception e) {
            pointsService.refund(user.getId(), cost, "home_design_strict_edit_refund");
            throw new ResponseStatusException(HttpStatus.INTERNAL_SERVER_ERROR, "无法保存编辑任务");
        }
        editJob = jobRepository.save(editJob);

        HomeDesignGenerationItem draft = new HomeDesignGenerationItem();
        draft.setJobId(editJob.getId());
        draft.setRoomId(source.getRoomId());
        draft.setSourceItemId(source.getId());
        draft.setItemType(source.getItemType());
        draft.setStatus("RUNNING");
        draft.setProgressPercent(10);
        draft.setPointsCost(cost);
        draft.setBirdsEyeView(source.getBirdsEyeView());
        draft.setSelectedCurrent(false);
        draft = itemRepository.save(draft);

        try {
            String mime =
                    source.getMimeType() == null || source.getMimeType().isBlank()
                            ? sniffImageMime(sourceBytes)
                            : source.getMimeType();
            String promptForApi = strictFidelityPrompt(instruction);
            byte[] out =
                    imageToolExecutor.nanoBananaEditImages(
                            promptForApi,
                            List.of(new NanoBananaInlineImage(mime, sourceBytes)),
                            aspect,
                            size);
            if (out == null || out.length == 0) {
                throw new IllegalStateException("编辑结果为空");
            }
            String outMime = sniffImageMime(out);
            String ext = extensionFromMime(outMime);
            String key =
                    objectStorageService.putStudioObject(
                            user.getId(),
                            ext,
                            new ByteArrayInputStream(out),
                            out.length,
                            outMime);
            draft.setObjectKey(key);
            draft.setImageUrl(objectStorageService.browserReadableUrl(key));
            draft.setMimeType(outMime);
            draft.setStatus("SUCCEEDED");
            draft.setProgressPercent(100);
            draft.setErrorMessage(null);
            draft = itemRepository.save(draft);
            editJob.setStatus("SUCCEEDED");
            jobRepository.save(editJob);
            return toItemDto(draft);
        } catch (RuntimeException e) {
            draft.setStatus("FAILED");
            draft.setProgressPercent(100);
            String msg = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
            draft.setErrorMessage(msg.length() > 1000 ? msg.substring(0, 1000) : msg);
            itemRepository.save(draft);
            editJob.setStatus("FAILED");
            jobRepository.save(editJob);
            pointsService.refund(user.getId(), cost, "home_design_strict_edit_refund");
            throw e instanceof ResponseStatusException
                    ? e
                    : new ResponseStatusException(HttpStatus.BAD_GATEWAY, "严格保真编辑失败：" + msg);
        }
    }

    private static String strictFidelityPrompt(String instruction) {
        return "Use the supplied image as the sole reference. Change only the explicitly requested detail. "
                + "Keep composition, camera angle, room structure, object placement, style, lighting, "
                + "and every unmentioned region unchanged. Do not add, remove, or redesign anything else.\n\n"
                + (instruction == null ? "" : instruction);
    }

    private static String sniffImageMime(byte[] bytes) {
        if (bytes != null
                && bytes.length >= 3
                && (bytes[0] & 0xff) == 0xff
                && (bytes[1] & 0xff) == 0xd8) {
            return "image/jpeg";
        }
        if (bytes != null
                && bytes.length >= 12
                && bytes[0] == 'R'
                && bytes[1] == 'I'
                && bytes[2] == 'F'
                && bytes[3] == 'F') {
            return "image/webp";
        }
        return "image/png";
    }

    @Transactional(readOnly = true)
    public List<SelectedImage> listSelectedImages(String username, long projectId) {
        projectService.requireProject(username, projectId);
        List<HomeDesignRoom> rooms = roomRepository.findAllByProjectIdOrderByIdAsc(projectId);
        List<SelectedImage> out = new ArrayList<>();
        for (HomeDesignRoom room : rooms) {
            if (room.getCurrentItemId() == null) {
                continue;
            }
            itemRepository
                    .findById(room.getCurrentItemId())
                    .filter(it -> "SUCCEEDED".equals(it.getStatus()) && it.getObjectKey() != null)
                    .ifPresent(
                            it -> {
                                String ext = extensionFromMime(it.getMimeType());
                                String safe =
                                        (room.getName() == null ? "room" : room.getName())
                                                .replaceAll("[\\\\/:*?\"<>|]", "_");
                                out.add(
                                        new SelectedImage(
                                                it.getObjectKey(),
                                                String.format("%02d-%s.%s", out.size() + 1, safe, ext)));
                            });
        }
        // also include selected birds-eye from latest jobs
        List<HomeDesignGenerationJob> jobs =
                jobRepository.findAllByProjectIdOrderByCreatedAtDesc(projectId);
        for (HomeDesignGenerationJob job : jobs) {
            for (HomeDesignGenerationItem item : itemRepository.findAllByJobIdOrderByIdAsc(job.getId())) {
                if (!"BIRDS_EYE".equals(item.getItemType())
                        || !item.isSelectedCurrent()
                        || item.getObjectKey() == null) {
                    continue;
                }
                String ext = extensionFromMime(item.getMimeType());
                String view = item.getBirdsEyeView() == null ? "birdseye" : item.getBirdsEyeView();
                out.add(new SelectedImage(item.getObjectKey(), "birdseye-" + view + "." + ext));
            }
        }
        return out;
    }

    public record SelectedImage(String objectKey, String fileName) {}

    private static String extensionFromMime(String mime) {
        String m = mime == null ? "" : mime.toLowerCase(Locale.ROOT);
        if (m.contains("jpeg") || m.contains("jpg")) {
            return "jpg";
        }
        if (m.contains("webp")) {
            return "webp";
        }
        return "png";
    }

    private HomeDesignGenerationJobDto toDto(
            HomeDesignGenerationJob job, List<HomeDesignGenerationItem> items) {
        return new HomeDesignGenerationJobDto(
                job.getId(),
                job.getProjectId(),
                job.getStatus(),
                job.isCancelRequested(),
                job.getCreatedAt() == null ? "" : ISO_LDT.format(job.getCreatedAt()),
                job.getUpdatedAt() == null ? "" : ISO_LDT.format(job.getUpdatedAt()),
                items.stream().map(this::toItemDto).toList());
    }

    private HomeDesignGenerationItemDto toItemDto(HomeDesignGenerationItem item) {
        return new HomeDesignGenerationItemDto(
                item.getId(),
                item.getRoomId(),
                item.getSourceItemId(),
                item.getItemType(),
                item.getStatus(),
                item.getProgressPercent(),
                item.getPointsCost(),
                item.getErrorMessage(),
                item.getImageUrl(),
                item.getMimeType(),
                item.isSelectedCurrent(),
                item.getBirdsEyeView());
    }

    private User requireUser(String username) {
        if (username == null || username.isBlank()) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录");
        }
        return userRepository
                .findByUsername(username.strip())
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录"));
    }

    private static String blankOr(String s, String fallback) {
        if (s == null || s.isBlank()) {
            return fallback;
        }
        return s.strip();
    }
}
