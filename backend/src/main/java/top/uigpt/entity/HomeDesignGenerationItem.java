package top.uigpt.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreUpdate;
import jakarta.persistence.Table;
import lombok.Getter;
import lombok.Setter;

import java.time.LocalDateTime;

@Getter
@Setter
@Entity
@Table(name = "home_design_generation_items")
public class HomeDesignGenerationItem {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "job_id", nullable = false)
    private Long jobId;

    @Column(name = "room_id")
    private Long roomId;

    /** 严格保真编辑时指向被替换的来源图；空表示首次生成图。 */
    @Column(name = "source_item_id")
    private Long sourceItemId;

    /** ROOM / BIRDS_EYE */
    @Column(name = "item_type", nullable = false, length = 32)
    private String itemType;

    /** QUEUED / RUNNING / SUCCEEDED / FAILED / CANCELLED */
    @Column(nullable = false, length = 32)
    private String status = "QUEUED";

    /** 仅表示本地生成阶段进度，无法代表上游模型的精确采样进度。 */
    @Column(name = "progress_percent", nullable = false)
    private int progressPercent = 0;

    @Column(name = "points_cost", nullable = false)
    private int pointsCost;

    @Column(name = "error_message", length = 1000)
    private String errorMessage;

    @Column(name = "object_key", length = 512)
    private String objectKey;

    @Column(name = "image_url", length = 1024)
    private String imageUrl;

    @Column(name = "mime_type", length = 64)
    private String mimeType;

    @Column(name = "selected_current", nullable = false)
    private boolean selectedCurrent = false;

    @Column(name = "birds_eye_view", length = 32)
    private String birdsEyeView;

    @Column(name = "created_at", nullable = false, updatable = false)
    private LocalDateTime createdAt;

    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;

    @PrePersist
    void prePersist() {
        LocalDateTime n = LocalDateTime.now();
        if (createdAt == null) {
            createdAt = n;
        }
        updatedAt = n;
    }

    @PreUpdate
    void preUpdate() {
        updatedAt = LocalDateTime.now();
    }
}
