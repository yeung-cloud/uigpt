package top.uigpt.service;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;
import top.uigpt.dto.RagDocumentBatchDeleteResponse;
import top.uigpt.dto.RagDocumentDetailResponse;
import top.uigpt.dto.RagDocumentListItemResponse;
import top.uigpt.dto.RagDocumentPageResponse;
import top.uigpt.entity.KnowledgeBase;
import top.uigpt.entity.KnowledgeDocument;
import top.uigpt.repository.KnowledgeDocumentRepository;

import java.nio.charset.StandardCharsets;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;

@Slf4j
@Service
@RequiredArgsConstructor
public class KnowledgeDocumentService {

    private static final int PREVIEW_MAX = 200;
    /** 单文件 chunk 上限（chunk 约 200～300 字后条数增多，适当放宽） */
    private static final int MAX_CHUNKS_PER_FILE = 120;
    private static final int MAX_IMPORT_TOTAL = 200;
    private static final int MAX_FILES = 10;
    private static final int BATCH_DELETE_MAX = 200;
    private static final DateTimeFormatter ISO_LDT = DateTimeFormatter.ISO_LOCAL_DATE_TIME;

    private final KnowledgeDocumentRepository repository;
    private final RagService ragService;
    private final KnowledgeDocumentTextExtractor knowledgeDocumentTextExtractor;
    private final KnowledgeSentenceOptimizerService knowledgeSentenceOptimizerService;
    private final KnowledgeBaseService knowledgeBaseService;

    @Transactional(readOnly = true)
    public RagDocumentPageResponse list(int page, int size) {
        KnowledgeBase pub = knowledgeBaseService.requirePublicBase();
        return listByBaseId(pub.getId(), page, size);
    }

    @Transactional(readOnly = true)
    public RagDocumentPageResponse listByBaseId(long baseId, int page, int size) {
        int p = Math.max(0, page);
        int s = Math.min(100, Math.max(1, size));
        Page<KnowledgeDocument> pg =
                repository.findAllByKnowledgeBaseIdOrderByCreatedAtDesc(baseId, PageRequest.of(p, s));
        List<RagDocumentListItemResponse> content =
                pg.getContent().stream().map(this::toListItem).toList();
        return RagDocumentPageResponse.builder()
                .content(content)
                .totalElements(pg.getTotalElements())
                .totalPages(pg.getTotalPages())
                .number(pg.getNumber())
                .size(pg.getSize())
                .build();
    }

    @Transactional(readOnly = true)
    public RagDocumentPageResponse listForUser(String username, long baseId, int page, int size) {
        knowledgeBaseService.requireWritableBase(username, baseId);
        return listByBaseId(baseId, page, size);
    }

    @Transactional(readOnly = true)
    public RagDocumentDetailResponse getByPointId(String pointId) {
        String pid = requirePointId(pointId);
        KnowledgeDocument doc =
                repository
                        .findByPointId(pid)
                        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "条目不存在"));
        KnowledgeBase pub = knowledgeBaseService.requirePublicBase();
        if (!pub.getId().equals(doc.getKnowledgeBaseId())) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "条目不存在");
        }
        return toDetail(doc);
    }

    @Transactional(readOnly = true)
    public RagDocumentDetailResponse getByPointIdInBase(String username, long baseId, String pointId) {
        knowledgeBaseService.requireWritableBase(username, baseId);
        String pid = requirePointId(pointId);
        KnowledgeDocument doc =
                repository
                        .findByPointIdAndKnowledgeBaseId(pid, baseId)
                        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "条目不存在"));
        return toDetail(doc);
    }

    /** 管理员公共库写入。 */
    public String create(String title, String text) {
        KnowledgeBase pub = knowledgeBaseService.ensurePublicBase();
        return createInBase(pub.getId(), title, text);
    }

    public String createInWritableBase(String username, long baseId, String title, String text) {
        knowledgeBaseService.requireWritableBase(username, baseId);
        return createInBase(baseId, title, text);
    }

    public String createInBase(long baseId, String title, String text) {
        if (text == null || text.isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "正文不能为空");
        }
        KnowledgeBase base = knowledgeBaseService.getRequired(baseId);
        String collection = ragService.collectionNameForBase(base);
        String id = UUID.randomUUID().toString();
        try {
            ragService.upsertKnowledgePoint(collection, id, title, text);
        } catch (IllegalArgumentException | IllegalStateException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, e.getMessage());
        }
        try {
            KnowledgeDocument d = new KnowledgeDocument();
            d.setKnowledgeBaseId(baseId);
            d.setPointId(id);
            d.setTitle(blankToNull(title));
            d.setContent(text.strip());
            repository.save(d);
            return id;
        } catch (Exception e) {
            log.warn("知识库 MySQL 保存失败，尝试删除 Qdrant pointId={}", id, e);
            try {
                ragService.deleteKnowledgePoints(collection, List.of(id));
            } catch (Exception ex) {
                log.warn("回滚 Qdrant 失败 pointId={}", id, ex);
            }
            throw new ResponseStatusException(
                    HttpStatus.INTERNAL_SERVER_ERROR, "保存知识库条目失败，请稍后重试");
        }
    }

    @Transactional
    public void deleteByPointId(String pointId) {
        String pid = requirePointId(pointId);
        KnowledgeDocument doc =
                repository
                        .findByPointId(pid)
                        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "条目不存在"));
        KnowledgeBase pub = knowledgeBaseService.requirePublicBase();
        if (!pub.getId().equals(doc.getKnowledgeBaseId())) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "条目不存在");
        }
        String collection = ragService.collectionNameForBase(pub);
        try {
            ragService.deleteKnowledgePoints(collection, List.of(pid));
        } catch (IllegalStateException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, e.getMessage());
        }
        repository.deleteByPointId(pid);
    }

    @Transactional
    public void deleteByPointIdInBase(String username, long baseId, String pointId) {
        knowledgeBaseService.requireWritableBase(username, baseId);
        String pid = requirePointId(pointId);
        KnowledgeDocument doc =
                repository
                        .findByPointIdAndKnowledgeBaseId(pid, baseId)
                        .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "条目不存在"));
        KnowledgeBase base = knowledgeBaseService.getRequired(baseId);
        String collection = ragService.collectionNameForBase(base);
        try {
            ragService.deleteKnowledgePoints(collection, List.of(pid));
        } catch (IllegalStateException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, e.getMessage());
        }
        repository.delete(doc);
    }

    /**
     * 按 pointId 批量删除：仅删除库中存在的行；先删 Qdrant 再删 MySQL，与 {@link #deleteByPointId(String)} 一致。
     *
     * @return 已删除条数及请求中不存在的 id（不影响其余条目的删除）
     */
    @Transactional
    public RagDocumentBatchDeleteResponse deleteByPointIds(List<String> rawPointIds) {
        KnowledgeBase pub = knowledgeBaseService.requirePublicBase();
        return deleteByPointIdsInBase(pub.getId(), rawPointIds);
    }

    @Transactional
    public RagDocumentBatchDeleteResponse deleteByPointIdsInBase(
            String username, long baseId, List<String> rawPointIds) {
        knowledgeBaseService.requireWritableBase(username, baseId);
        return deleteByPointIdsInBase(baseId, rawPointIds);
    }

    private RagDocumentBatchDeleteResponse deleteByPointIdsInBase(long baseId, List<String> rawPointIds) {
        if (rawPointIds == null || rawPointIds.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "未选择任何条目");
        }
        LinkedHashSet<String> unique = new LinkedHashSet<>();
        for (String raw : rawPointIds) {
            if (raw == null || raw.isBlank()) {
                continue;
            }
            unique.add(raw.strip());
        }
        if (unique.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "pointId 无效");
        }
        if (unique.size() > BATCH_DELETE_MAX) {
            throw new ResponseStatusException(
                    HttpStatus.BAD_REQUEST, "一次最多删除 " + BATCH_DELETE_MAX + " 条");
        }
        List<String> requested = new ArrayList<>(unique);
        List<KnowledgeDocument> found =
                repository.findAllByKnowledgeBaseIdAndPointIdIn(baseId, requested);
        Set<String> foundIds =
                found.stream().map(KnowledgeDocument::getPointId).collect(Collectors.toSet());
        List<String> notFound =
                requested.stream().filter(id -> !foundIds.contains(id)).collect(Collectors.toList());
        List<String> toRemove =
                found.stream().map(KnowledgeDocument::getPointId).collect(Collectors.toList());
        if (toRemove.isEmpty()) {
            return RagDocumentBatchDeleteResponse.builder().deleted(0).notFound(notFound).build();
        }
        KnowledgeBase base = knowledgeBaseService.getRequired(baseId);
        String collection = ragService.collectionNameForBase(base);
        try {
            ragService.deleteKnowledgePoints(collection, toRemove);
        } catch (IllegalStateException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, e.getMessage());
        }
        repository.deleteAllInBatch(found);
        return RagDocumentBatchDeleteResponse.builder().deleted(toRemove.size()).notFound(notFound).build();
    }

    /** 兼容旧接口：每条创建 MySQL + Qdrant（公共库）。 */
    public int batchFromPlainTexts(List<String> texts) {
        if (texts == null || texts.isEmpty()) {
            return 0;
        }
        long baseId = knowledgeBaseService.ensurePublicBase().getId();
        int n = 0;
        for (String raw : texts) {
            if (raw == null) {
                continue;
            }
            String t = raw.strip();
            if (t.isEmpty()) {
                continue;
            }
            try {
                createInBase(baseId, null, t);
                n++;
            } catch (ResponseStatusException e) {
                log.warn("批量写入跳过一条: {}", e.getReason());
            }
        }
        return n;
    }

    public int importFiles(MultipartFile[] files) {
        long baseId = knowledgeBaseService.ensurePublicBase().getId();
        return importFilesIntoBase(baseId, files);
    }

    public int importFilesIntoBase(long baseId, MultipartFile[] files) {
        if (files == null || files.length == 0) {
            return 0;
        }
        knowledgeBaseService.getRequired(baseId);
        int fileCount = Math.min(files.length, MAX_FILES);
        int total = 0;
        for (int fi = 0; fi < fileCount && total < MAX_IMPORT_TOTAL; fi++) {
            MultipartFile f = files[fi];
            if (f == null || f.isEmpty()) {
                continue;
            }
            String name = f.getOriginalFilename() != null ? f.getOriginalFilename() : "upload";
            String ext = extension(name).toLowerCase(Locale.ROOT);
            if (!isAllowedTextImportExtension(ext)) {
                throw new ResponseStatusException(
                        HttpStatus.BAD_REQUEST, "仅支持文本类资料：PDF、Word、TXT、Markdown、CSV（不支持图片）: " + name);
            }
            int budget = MAX_IMPORT_TOTAL - total;
            int added;
            try {
                if (".csv".equals(ext)) {
                    String raw = new String(f.getBytes(), StandardCharsets.UTF_8);
                    added = importCsvContent(baseId, raw, budget);
                } else {
                    String plain = knowledgeDocumentTextExtractor.extractPlainText(f, ext);
                    added = importPlainStructuredContent(baseId, plain, basename(name), budget);
                }
            } catch (ResponseStatusException e) {
                throw e;
            } catch (Exception e) {
                log.warn("导入失败 {}", name, e);
                String detail = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
                String prefix =
                        isLikelyVectorOrRagFailure(e)
                                ? "知识库写入失败（向量库/RAG 配置，非文件格式问题）"
                                : "无法解析文件";
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, prefix + ": " + name + " — " + detail);
            }
            total += added;
        }
        return total;
    }

    private static boolean isAllowedTextImportExtension(String ext) {
        return switch (ext) {
            case ".pdf", ".doc", ".docx", ".txt", ".md", ".markdown", ".csv" -> true;
            default -> false;
        };
    }

    private int importPlainStructuredContent(long baseId, String text, String filenameStem, int budget) {
        if (budget <= 0) {
            return 0;
        }
        String stem = filenameStem != null ? filenameStem.strip() : "";
        String title0 = stem.isEmpty() ? null : stem;
        return createChunkedSlices(baseId, title0, text, budget);
    }

    /**
     * 对正文做段落/句号切分、复杂句 LLM 优化、语义合并后逐条写入。
     *
     * @param title 非空则写入首条 chunk 的标题，其余 chunk 标题为 null
     * @return 实际写入条数
     */
    private int createChunkedSlices(long baseId, String title, String content, int budget) {
        if (budget <= 0 || content == null) {
            return 0;
        }
        String c0 = content.strip();
        if (c0.isEmpty()) {
            return 0;
        }
        List<String> chunks =
                new ArrayList<>(
                        KnowledgeChunkPipeline.buildChunks(
                                c0, knowledgeSentenceOptimizerService::polishIfComplex));
        if (chunks.isEmpty()) {
            return 0;
        }
        if (chunks.size() > MAX_CHUNKS_PER_FILE) {
            chunks = new ArrayList<>(chunks.subList(0, MAX_CHUNKS_PER_FILE));
        }
        int n = 0;
        for (int i = 0; i < chunks.size() && n < budget; i++) {
            String piece = chunks.get(i).strip();
            if (piece.isEmpty()) {
                continue;
            }
            String t = (i == 0 && title != null && !title.isBlank()) ? title : null;
            createInBase(baseId, t, piece);
            n++;
        }
        return n;
    }

    private int importCsvContent(long baseId, String text, int budget) {
        if (budget <= 0) {
            return 0;
        }
        String[] lines = text.split("\r?\n");
        if (lines.length == 0) {
            return 0;
        }
        String[] headerCells = splitCsvLine(lines[0]);
        int titleIdx = -1;
        int contentIdx = -1;
        for (int i = 0; i < headerCells.length; i++) {
            String h = headerCells[i].strip().toLowerCase(Locale.ROOT);
            if (h.equals("title") || h.equals("标题")) {
                titleIdx = i;
            }
            if (h.equals("content") || h.equals("text") || h.equals("正文")) {
                contentIdx = i;
            }
        }
        int n = 0;
        if (contentIdx >= 0) {
            for (int r = 1; r < lines.length && n < budget; r++) {
                String line = lines[r].strip();
                if (line.isEmpty()) {
                    continue;
                }
                String[] cells = splitCsvLine(line);
                String content =
                        contentIdx < cells.length ? cells[contentIdx].strip() : "";
                if (content.isEmpty()) {
                    continue;
                }
                String title =
                        titleIdx >= 0 && titleIdx < cells.length
                                ? blankToNull(cells[titleIdx].strip())
                                : null;
                n += createChunkedSlices(baseId, title, content, budget - n);
                if (n >= budget) {
                    break;
                }
            }
            return n;
        }
        for (int r = 0; r < lines.length && n < budget; r++) {
            String line = lines[r].strip();
            if (line.isEmpty()) {
                continue;
            }
            String[] cells = splitCsvLine(line);
            String content = cells.length > 0 ? cells[0].strip() : "";
            if (content.isEmpty()) {
                continue;
            }
            n += createChunkedSlices(baseId, null, content, budget - n);
            if (n >= budget) {
                break;
            }
        }
        return n;
    }

    /** 简单逗号切分（不支持字段内引号逗号）。 */
    private static String[] splitCsvLine(String line) {
        if (line == null) {
            return new String[0];
        }
        String[] parts = line.split(",", -1);
        for (int i = 0; i < parts.length; i++) {
            parts[i] = parts[i].strip();
        }
        return parts;
    }

    private static boolean isLikelyVectorOrRagFailure(Throwable e) {
        for (Throwable t = e; t != null; t = t.getCause()) {
            String m = t.getMessage();
            if (m == null) {
                continue;
            }
            if (m.contains("向量库")
                    || m.contains("Qdrant")
                    || m.contains("UIGPT_RAG_")
                    || m.contains("embedding 失败")
                    || m.contains("RAG 未就绪")) {
                return true;
            }
            if (m.contains("401") && (m.contains("API key") || m.contains("Unauthorized"))) {
                return true;
            }
            if (m.contains("Must provide an API key") || m.contains("Authorization bearer")) {
                return true;
            }
            if (m.contains("I/O error") && (m.contains("qdrant") || m.contains("/collections/"))) {
                return true;
            }
            if (m.contains("doesn't exist") && m.contains("Collection")) {
                return true;
            }
        }
        return false;
    }

    private static String basename(String filename) {
        if (filename == null || filename.isBlank()) {
            return "";
        }
        int slash = Math.max(filename.lastIndexOf('/'), filename.lastIndexOf('\\'));
        String base = slash >= 0 ? filename.substring(slash + 1) : filename;
        int dot = base.lastIndexOf('.');
        return dot > 0 ? base.substring(0, dot) : base;
    }

    private static String extension(String filename) {
        if (filename == null) {
            return "";
        }
        int dot = filename.lastIndexOf('.');
        return dot >= 0 ? filename.substring(dot) : "";
    }

    private static String blankToNull(String s) {
        if (s == null || s.isBlank()) {
            return null;
        }
        return s.strip();
    }

    private static String requirePointId(String pointId) {
        if (pointId == null || pointId.isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "pointId 无效");
        }
        return pointId.strip();
    }

    private RagDocumentListItemResponse toListItem(KnowledgeDocument d) {
        return RagDocumentListItemResponse.builder()
                .id(d.getPointId())
                .title(d.getTitle())
                .preview(preview(d.getContent()))
                .createdAt(d.getCreatedAt() != null ? ISO_LDT.format(d.getCreatedAt()) : "")
                .build();
    }

    private RagDocumentDetailResponse toDetail(KnowledgeDocument d) {
        return RagDocumentDetailResponse.builder()
                .id(d.getPointId())
                .title(d.getTitle())
                .text(d.getContent())
                .createdAt(d.getCreatedAt() != null ? ISO_LDT.format(d.getCreatedAt()) : "")
                .build();
    }

    private static String preview(String content) {
        if (content == null || content.isEmpty()) {
            return "";
        }
        String oneLine = content.replace('\n', ' ').replace('\r', ' ').strip();
        if (oneLine.length() <= PREVIEW_MAX) {
            return oneLine;
        }
        return oneLine.substring(0, PREVIEW_MAX) + "…";
    }
}
