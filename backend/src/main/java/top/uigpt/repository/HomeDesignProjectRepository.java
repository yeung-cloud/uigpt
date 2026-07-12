package top.uigpt.repository;

import org.springframework.data.jpa.repository.JpaRepository;
import top.uigpt.entity.HomeDesignProject;

import java.util.List;
import java.util.Optional;

public interface HomeDesignProjectRepository extends JpaRepository<HomeDesignProject, Long> {

    List<HomeDesignProject> findAllByUserIdOrderByUpdatedAtDesc(Long userId);

    Optional<HomeDesignProject> findByIdAndUserId(Long id, Long userId);
}
