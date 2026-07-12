package top.uigpt.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import top.uigpt.entity.KnowledgeBase;

import java.util.List;
import java.util.Optional;

public interface KnowledgeBaseRepository extends JpaRepository<KnowledgeBase, Long> {

    Optional<KnowledgeBase> findFirstByPublicBaseTrueOrderByIdAsc();

    List<KnowledgeBase> findAllByUserIdAndPublicBaseFalseOrderByUpdatedAtDesc(Long userId);

    boolean existsByUserIdAndNameIgnoreCase(Long userId, String name);
}
