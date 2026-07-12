package top.uigpt.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import top.uigpt.entity.HomeDesignRoom;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

public interface HomeDesignRoomRepository extends JpaRepository<HomeDesignRoom, Long> {

    List<HomeDesignRoom> findAllByProjectIdOrderByIdAsc(Long projectId);

    List<HomeDesignRoom> findAllByFloorIdOrderByIdAsc(Long floorId);

    Optional<HomeDesignRoom> findByIdAndProjectId(Long id, Long projectId);

    List<HomeDesignRoom> findAllByProjectIdAndIdIn(Long projectId, Collection<Long> ids);

    void deleteByProjectId(Long projectId);
}
