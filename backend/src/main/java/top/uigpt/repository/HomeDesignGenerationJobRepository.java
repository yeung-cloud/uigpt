package top.uigpt.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import top.uigpt.entity.HomeDesignGenerationJob;

import java.util.List;
import java.util.Optional;

public interface HomeDesignGenerationJobRepository extends JpaRepository<HomeDesignGenerationJob, Long> {

    List<HomeDesignGenerationJob> findAllByProjectIdOrderByCreatedAtDesc(Long projectId);

    Optional<HomeDesignGenerationJob> findFirstByProjectIdAndStatusInOrderByCreatedAtDesc(
            Long projectId, List<String> statuses);

    Optional<HomeDesignGenerationJob> findByIdAndProjectId(Long id, Long projectId);
}
