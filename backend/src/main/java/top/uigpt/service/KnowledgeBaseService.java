package top.uigpt.service;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import top.uigpt.dto.KnowledgeBaseCreateRequest;
import top.uigpt.dto.KnowledgeBaseSummary;
import top.uigpt.dto.RagDocumentListItemResponse;
import top.uigpt.dto.RagDocumentPageResponse;
import top.uigpt.entity.KnowledgeBase;
import top.uigpt.entity.KnowledgeDocument;
import top.uigpt.entity.User;
import top.uigpt.repository.KnowledgeBaseRepository;
import top.uigpt.repository.KnowledgeDocumentRepository;
import top.uigpt.repository.UserRepository;

import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.List;

@Slf4j
@Service
@RequiredArgsConstructor
public class KnowledgeBaseService {

    public static final String PUBLIC_BASE_NAME = "公共知识库";
    private static final int PREVIEW_MAX = 200;
    private static final DateTimeFormatter ISO_LDT = DateTimeFormatter.ISO_LOCAL_DATE_TIME;

    private final KnowledgeBaseRepository knowledgeBaseRepository;
    private final KnowledgeDocumentRepository knowledgeDocumentRepository;
    private final UserRepository userRepository;
    private final AdminAuthorizationService adminAuthorizationService;
    private final RagService ragService;

    @Transactional(readOnly = true)
    public KnowledgeBase getRequired(long baseId) {
        return findBaseOrNotFound(baseId);
    }

    /** 私有库：仅所有者可读可写。 */
    @Transactional(readOnly = true)
    public KnowledgeBase requireOwnedBase(String username, long baseId) {
        User user = requireUser(username);
        KnowledgeBase base = findBaseOrNotFound(baseId);
        if (base.isPublicBase() || base.getUserId() == null || !base.getUserId().equals(user.getId())) {
            throw notFound();
        }
        return base;
    }

    /** 可读：公共库对已登录用户可读；私有库仅所有者。 */
    @Transactional(readOnly = true)
    public KnowledgeBase requireReadableBase(String username, long baseId) {
        User user = requireUser(username);
        KnowledgeBase base = findBaseOrNotFound(baseId);
        if (base.isPublicBase()) {
            return base;
        }
        if (base.getUserId() != null && base.getUserId().equals(user.getId())) {
            return base;
        }
        throw notFound();
    }

    /** 可写：公共库仅超级管理员；私有库仅所有者。 */
    @Transactional(readOnly = true)
    public KnowledgeBase requireWritableBase(String username, long baseId) {
        User user = requireUser(username);
        KnowledgeBase base = findBaseOrNotFound(baseId);
        if (base.isPublicBase()) {
            if (!adminAuthorizationService.isSuperAdmin(username)) {
                throw new ResponseStatusException(HttpStatus.FORBIDDEN, "需要超级管理员权限");
            }
            return base;
        }
        if (base.getUserId() != null && base.getUserId().equals(user.getId())) {
            return base;
        }
        throw notFound();
    }

    @Transactional(readOnly = true)
    public KnowledgeBase requirePublicBase() {
        return knowledgeBaseRepository
                .findFirstByPublicBaseTrueOrderByIdAsc()
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.INTERNAL_SERVER_ERROR, "公共知识库未初始化"));
    }

    @Transactional
    public KnowledgeBase ensurePublicBase() {
        return knowledgeBaseRepository
                .findFirstByPublicBaseTrueOrderByIdAsc()
                .orElseGet(
                        () -> {
                            KnowledgeBase pub = new KnowledgeBase();
                            pub.setName(PUBLIC_BASE_NAME);
                            pub.setDescription("系统公共知识库");
                            pub.setPublicBase(true);
                            pub.setUserId(null);
                            return knowledgeBaseRepository.save(pub);
                        });
    }

    @Transactional
    public KnowledgeBaseSummary createPrivate(String username, KnowledgeBaseCreateRequest request) {
        User user = requireUser(username);
        String name = request.getName() == null ? "" : request.getName().strip();
        if (name.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "名称不能为空");
        }
        if (knowledgeBaseRepository.existsByUserIdAndNameIgnoreCase(user.getId(), name)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "已存在同名知识库");
        }
        KnowledgeBase base = new KnowledgeBase();
        base.setUserId(user.getId());
        base.setName(name);
        base.setDescription(blankToNull(request.getDescription()));
        base.setPublicBase(false);
        KnowledgeBase saved = knowledgeBaseRepository.save(base);
        return toSummary(saved);
    }

    @Transactional(readOnly = true)
    public List<KnowledgeBaseSummary> listVisible(String username) {
        User user = requireUser(username);
        List<KnowledgeBaseSummary> out = new ArrayList<>();
        if (adminAuthorizationService.isSuperAdmin(username)) {
            knowledgeBaseRepository
                    .findFirstByPublicBaseTrueOrderByIdAsc()
                    .ifPresent(b -> out.add(toSummary(b)));
        }
        for (KnowledgeBase b :
                knowledgeBaseRepository.findAllByUserIdAndPublicBaseFalseOrderByUpdatedAtDesc(user.getId())) {
            out.add(toSummary(b));
        }
        return out;
    }

    @Transactional
    public void deleteOwnedPrivateBase(String username, long baseId) {
        KnowledgeBase base = requireOwnedBase(username, baseId);
        deleteBaseAndDocuments(base);
    }

    @Transactional(readOnly = true)
    public RagDocumentPageResponse listDocuments(String username, long baseId, Pageable pageable) {
        KnowledgeBase base = findBaseOrNotFound(baseId);
        if (base.isPublicBase()) {
            requireWritableBase(username, baseId);
        } else {
            requireOwnedBase(username, baseId);
        }
        Page<KnowledgeDocument> pg =
                knowledgeDocumentRepository.findAllByKnowledgeBaseIdOrderByCreatedAtDesc(baseId, pageable);
        List<RagDocumentListItemResponse> content = pg.getContent().stream().map(this::toListItem).toList();
        return RagDocumentPageResponse.builder()
                .content(content)
                .totalElements(pg.getTotalElements())
                .totalPages(pg.getTotalPages())
                .number(pg.getNumber())
                .size(pg.getSize())
                .build();
    }

    private void deleteBaseAndDocuments(KnowledgeBase base) {
        List<KnowledgeDocument> docs = knowledgeDocumentRepository.findAllByKnowledgeBaseId(base.getId());
        if (!docs.isEmpty()) {
            List<String> pointIds = docs.stream().map(KnowledgeDocument::getPointId).toList();
            String collection = ragService.collectionNameForBase(base);
            try {
                ragService.deleteKnowledgePoints(collection, pointIds);
            } catch (IllegalStateException e) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, e.getMessage());
            }
            knowledgeDocumentRepository.deleteAllInBatch(docs);
        }
        knowledgeBaseRepository.delete(base);
    }

    private KnowledgeBase findBaseOrNotFound(long baseId) {
        return knowledgeBaseRepository.findById(baseId).orElseThrow(this::notFound);
    }

    private User requireUser(String username) {
        if (username == null || username.isBlank()) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录");
        }
        return userRepository
                .findByUsername(username.strip())
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录"));
    }

    private ResponseStatusException notFound() {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, "知识库不存在");
    }

    private static KnowledgeBaseSummary toSummary(KnowledgeBase b) {
        return KnowledgeBaseSummary.builder()
                .id(b.getId())
                .name(b.getName())
                .description(b.getDescription())
                .publicBase(b.isPublicBase())
                .build();
    }

    private RagDocumentListItemResponse toListItem(KnowledgeDocument d) {
        return RagDocumentListItemResponse.builder()
                .id(d.getPointId())
                .title(d.getTitle())
                .preview(preview(d.getContent()))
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

    private static String blankToNull(String s) {
        if (s == null || s.isBlank()) {
            return null;
        }
        return s.strip();
    }
}
