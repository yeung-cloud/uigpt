package top.uigpt.controller;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;
import top.uigpt.dto.KnowledgeBaseCreateRequest;
import top.uigpt.dto.KnowledgeBaseSummary;
import top.uigpt.dto.RagDocumentBatchDeleteRequest;
import top.uigpt.dto.RagDocumentBatchDeleteResponse;
import top.uigpt.dto.RagDocumentDetailResponse;
import top.uigpt.dto.RagDocumentPageResponse;
import top.uigpt.dto.RagImportTaskAcceptedResponse;
import top.uigpt.dto.RagImportTaskStatusResponse;
import top.uigpt.multipart.ByteArrayMultipartFile;
import top.uigpt.security.SecurityUtils;
import top.uigpt.service.KnowledgeBaseService;
import top.uigpt.service.KnowledgeDocumentService;
import top.uigpt.service.KnowledgeImportJobService;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

@RestController
@RequestMapping("/api/knowledge-bases")
@RequiredArgsConstructor
public class KnowledgeBaseController {

    private final KnowledgeBaseService knowledgeBaseService;
    private final KnowledgeDocumentService knowledgeDocumentService;
    private final KnowledgeImportJobService knowledgeImportJobService;

    @GetMapping
    public List<KnowledgeBaseSummary> list() {
        return knowledgeBaseService.listVisible(requireUser());
    }

    @PostMapping
    public KnowledgeBaseSummary create(@Valid @RequestBody KnowledgeBaseCreateRequest body) {
        return knowledgeBaseService.createPrivate(requireUser(), body);
    }

    @DeleteMapping("/{baseId}")
    public void delete(@PathVariable("baseId") long baseId) {
        knowledgeBaseService.deleteOwnedPrivateBase(requireUser(), baseId);
    }

    @GetMapping("/{baseId}/documents")
    public RagDocumentPageResponse listDocuments(
            @PathVariable("baseId") long baseId,
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size) {
        return knowledgeDocumentService.listForUser(requireUser(), baseId, page, size);
    }

    @PostMapping(value = "/{baseId}/documents/import", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<RagImportTaskAcceptedResponse> importDocuments(
            @PathVariable("baseId") long baseId,
            @RequestParam(value = "files", required = false) MultipartFile[] files) {
        String username = requireUser();
        MultipartFile[] arr = files == null ? new MultipartFile[0] : files;
        MultipartFile[] materialized;
        try {
            materialized = materializeUploads(arr);
        } catch (IOException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "读取上传文件失败: " + e.getMessage());
        }
        RagImportTaskAcceptedResponse body =
                knowledgeImportJobService.submit(username, baseId, materialized);
        return ResponseEntity.status(HttpStatus.ACCEPTED).body(body);
    }

    @GetMapping("/{baseId}/import-tasks/{taskId}")
    public RagImportTaskStatusResponse getImportTask(
            @PathVariable("baseId") long baseId, @PathVariable("taskId") String taskId) {
        String username = requireUser();
        knowledgeBaseService.requireWritableBase(username, baseId);
        return knowledgeImportJobService.getStatus(username, taskId);
    }

    @GetMapping("/{baseId}/documents/{pointId}")
    public RagDocumentDetailResponse getDocument(
            @PathVariable("baseId") long baseId, @PathVariable("pointId") String pointId) {
        return knowledgeDocumentService.getByPointIdInBase(requireUser(), baseId, pointId);
    }

    @PostMapping("/{baseId}/documents/batch-delete")
    public RagDocumentBatchDeleteResponse batchDelete(
            @PathVariable("baseId") long baseId, @Valid @RequestBody RagDocumentBatchDeleteRequest body) {
        return knowledgeDocumentService.deleteByPointIdsInBase(requireUser(), baseId, body.getPointIds());
    }

    @DeleteMapping("/{baseId}/documents/{pointId}")
    public void deleteDocument(
            @PathVariable("baseId") long baseId, @PathVariable("pointId") String pointId) {
        knowledgeDocumentService.deleteByPointIdInBase(requireUser(), baseId, pointId);
    }

    private static MultipartFile[] materializeUploads(MultipartFile[] files) throws IOException {
        List<MultipartFile> out = new ArrayList<>();
        for (MultipartFile f : files) {
            if (f == null || f.isEmpty()) {
                continue;
            }
            String original = safeBasename(f.getOriginalFilename());
            byte[] bytes = f.getBytes();
            out.add(new ByteArrayMultipartFile("files", original, f.getContentType(), bytes));
        }
        return out.toArray(MultipartFile[]::new);
    }

    private static String safeBasename(String originalFilename) {
        if (originalFilename == null || originalFilename.isBlank()) {
            return "upload";
        }
        String s = originalFilename.strip();
        int i = Math.max(s.lastIndexOf('/'), s.lastIndexOf('\\'));
        String base = i >= 0 ? s.substring(i + 1) : s;
        if (base.isBlank() || ".".equals(base) || "..".equals(base)) {
            return "upload";
        }
        return base;
    }

    private String requireUser() {
        String u = SecurityUtils.currentUsernameOrNull();
        if (u == null || u.isBlank()) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录或令牌无效");
        }
        return u;
    }
}
