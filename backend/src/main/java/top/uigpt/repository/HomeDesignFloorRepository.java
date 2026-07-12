package top.uigpt.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import top.uigpt.entity.HomeDesignFloor;

import java.util.List;
import java.util.Optional;

public interface HomeDesignFloorRepository extends JpaRepository<HomeDesignFloor, Long> {

    List<HomeDesignFloor> findAllByProjectIdOrderBySortOrderAsc(Long projectId);

    Optional<HomeDesignFloor> findByIdAndProjectId(Long id, Long projectId);

    void deleteByProjectId(Long projectId);
}
