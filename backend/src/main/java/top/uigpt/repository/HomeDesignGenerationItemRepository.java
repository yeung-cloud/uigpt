package top.uigpt.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import top.uigpt.entity.HomeDesignGenerationItem;

import java.util.List;
import java.util.Optional;

public interface HomeDesignGenerationItemRepository extends JpaRepository<HomeDesignGenerationItem, Long> {

    List<HomeDesignGenerationItem> findAllByJobIdOrderByIdAsc(Long jobId);

    Optional<HomeDesignGenerationItem> findByIdAndJobId(Long id, Long jobId);

    List<HomeDesignGenerationItem> findAllByRoomIdAndSelectedCurrentTrue(Long roomId);
}
