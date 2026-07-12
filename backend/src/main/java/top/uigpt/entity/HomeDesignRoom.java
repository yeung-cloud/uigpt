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
@Table(name = "home_design_rooms")
public class HomeDesignRoom {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "project_id", nullable = false)
    private Long projectId;

    @Column(name = "floor_id", nullable = false)
    private Long floorId;

    @Column(nullable = false, length = 128)
    private String name;

    @Column(name = "room_type", length = 64)
    private String roomType;

    @Column(name = "polygon_json", columnDefinition = "MEDIUMTEXT")
    private String polygonJson;

    @Column(name = "config_json", columnDefinition = "MEDIUMTEXT")
    private String configJson;

    @Column(name = "special_requirements", columnDefinition = "MEDIUMTEXT")
    private String specialRequirements;

    /** 当前采用的生成结果项 ID（可空） */
    @Column(name = "current_item_id")
    private Long currentItemId;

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
