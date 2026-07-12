package top.uigpt.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.web.server.ResponseStatusException;
import top.uigpt.dto.home.HomeDesignProjectDetail;
import top.uigpt.dto.home.HomeDesignProjectPatch;
import top.uigpt.entity.HomeDesignFloor;
import top.uigpt.entity.HomeDesignProject;
import top.uigpt.entity.HomeDesignRoom;
import top.uigpt.entity.User;
import top.uigpt.repository.HomeDesignFloorRepository;
import top.uigpt.repository.HomeDesignProjectRepository;
import top.uigpt.repository.HomeDesignRoomRepository;
import top.uigpt.repository.UserRepository;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class HomeDesignProjectServiceTest {

    @Mock
    private HomeDesignProjectRepository projectRepository;
    @Mock
    private HomeDesignFloorRepository floorRepository;
    @Mock
    private HomeDesignRoomRepository roomRepository;
    @Mock
    private UserRepository userRepository;

    private final ObjectMapper objectMapper = new ObjectMapper();
    private HomeDesignProjectService service;

    @BeforeEach
    void setUp() {
        service =
                new HomeDesignProjectService(
                        projectRepository,
                        floorRepository,
                        roomRepository,
                        userRepository,
                        objectMapper);
    }

    @Test
    void requireProjectRejectsAnotherOwner() {
        User alice = user(1L, "alice");
        HomeDesignProject project = project(10L, 2L, "bob-home");
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));
        when(projectRepository.findById(10L)).thenReturn(Optional.of(project));

        assertThatThrownBy(() -> service.requireProject("alice", 10L))
                .isInstanceOf(ResponseStatusException.class);
    }

    @Test
    void patchProjectUpdatesOnlyTheOwnersDraft() {
        User alice = user(1L, "alice");
        LocalDateTime before = LocalDateTime.now().minusMinutes(5);
        HomeDesignProject project = project(10L, 1L, "旧名称");
        project.setUpdatedAt(before);

        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));
        when(projectRepository.findById(10L)).thenReturn(Optional.of(project));
        when(projectRepository.save(any(HomeDesignProject.class)))
                .thenAnswer(inv -> inv.getArgument(0));
        when(floorRepository.findAllByProjectIdOrderBySortOrderAsc(10L)).thenReturn(List.of());
        when(roomRepository.findAllByProjectIdOrderByIdAsc(10L)).thenReturn(List.of());

        ObjectNode houseInfo = objectMapper.createObjectNode().put("floors", 2);
        HomeDesignProjectPatch patch =
                new HomeDesignProjectPatch("新名称", houseInfo, null, true);

        HomeDesignProjectDetail detail = service.patchProject("alice", 10L, patch);

        ArgumentCaptor<HomeDesignProject> captor = ArgumentCaptor.forClass(HomeDesignProject.class);
        verify(projectRepository).save(captor.capture());
        HomeDesignProject saved = captor.getValue();
        assertThat(saved.getName()).isEqualTo("新名称");
        assertThat(saved.isUsePublicKnowledge()).isTrue();
        assertThat(saved.getUpdatedAt()).isAfter(before);
        assertThat(detail.name()).isEqualTo("新名称");
    }

    @Test
    void deleteFloorRemovesRoomsAndKeepsAtLeastOneFloor() {
        User alice = user(1L, "alice");
        HomeDesignProject project = project(100L, 1L, "测试项目");
        HomeDesignFloor floor10 = floor(10L, 100L, 0, "1F");
        HomeDesignFloor floor11 = floor(11L, 100L, 1, "2F");
        HomeDesignRoom room = room(20L, 100L, 11L, "客厅");

        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));
        when(projectRepository.findById(100L)).thenReturn(Optional.of(project));
        when(floorRepository.findAllByProjectIdOrderBySortOrderAsc(100L))
                .thenReturn(List.of(floor10, floor11))
                .thenReturn(List.of(floor10));
        when(floorRepository.findByIdAndProjectId(11L, 100L)).thenReturn(Optional.of(floor11));
        when(roomRepository.findAllByFloorIdOrderByIdAsc(11L)).thenReturn(List.of(room));
        when(roomRepository.findAllByProjectIdOrderByIdAsc(100L)).thenReturn(List.of());
        when(projectRepository.save(any(HomeDesignProject.class)))
                .thenAnswer(inv -> inv.getArgument(0));

        service.deleteFloor("alice", 100L, 11L);

        verify(roomRepository).delete(room);
        verify(floorRepository).delete(floor11);
    }

    @Test
    void deleteFloorRejectsWhenOnlyOneFloorRemains() {
        User alice = user(1L, "alice");
        HomeDesignProject project = project(100L, 1L, "测试项目");
        HomeDesignFloor floor10 = floor(10L, 100L, 0, "1F");

        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));
        when(projectRepository.findById(100L)).thenReturn(Optional.of(project));
        when(floorRepository.findAllByProjectIdOrderBySortOrderAsc(100L))
                .thenReturn(List.of(floor10));

        assertThatThrownBy(() -> service.deleteFloor("alice", 100L, 10L))
                .isInstanceOf(ResponseStatusException.class)
                .hasMessageContaining("至少保留一层");

        verify(roomRepository, never()).delete(any());
        verify(floorRepository, never()).delete(any());
    }

    @Test
    void createProjectSeedsDefaultFloor() {
        User alice = user(1L, "alice");
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));
        when(projectRepository.save(any(HomeDesignProject.class)))
                .thenAnswer(
                        inv -> {
                            HomeDesignProject p = inv.getArgument(0);
                            p.setId(99L);
                            return p;
                        });
        when(floorRepository.save(any(HomeDesignFloor.class)))
                .thenAnswer(
                        inv -> {
                            HomeDesignFloor f = inv.getArgument(0);
                            f.setId(1L);
                            return f;
                        });
        when(floorRepository.findAllByProjectIdOrderBySortOrderAsc(99L))
                .thenAnswer(
                        inv -> {
                            HomeDesignFloor f = new HomeDesignFloor();
                            f.setId(1L);
                            f.setProjectId(99L);
                            f.setName("1F");
                            f.setSortOrder(0);
                            return List.of(f);
                        });
        when(roomRepository.findAllByProjectIdOrderByIdAsc(99L)).thenReturn(List.of());

        HomeDesignProjectDetail detail = service.createProject("alice", "我的全屋");

        assertThat(detail.id()).isEqualTo(99L);
        assertThat(detail.name()).isEqualTo("我的全屋");
        verify(floorRepository).save(any(HomeDesignFloor.class));
    }

    private static User user(long id, String username) {
        User u = new User();
        u.setId(id);
        u.setUsername(username);
        return u;
    }

    private static HomeDesignProject project(long id, long userId, String name) {
        HomeDesignProject p = new HomeDesignProject();
        p.setId(id);
        p.setUserId(userId);
        p.setName(name);
        p.setUsePublicKnowledge(false);
        p.setCreatedAt(LocalDateTime.now().minusHours(1));
        p.setUpdatedAt(LocalDateTime.now().minusHours(1));
        return p;
    }

    private static HomeDesignFloor floor(long id, long projectId, int sortOrder, String name) {
        HomeDesignFloor f = new HomeDesignFloor();
        f.setId(id);
        f.setProjectId(projectId);
        f.setSortOrder(sortOrder);
        f.setName(name);
        return f;
    }

    private static HomeDesignRoom room(long id, long projectId, long floorId, String name) {
        HomeDesignRoom r = new HomeDesignRoom();
        r.setId(id);
        r.setProjectId(projectId);
        r.setFloorId(floorId);
        r.setName(name);
        return r;
    }
}
