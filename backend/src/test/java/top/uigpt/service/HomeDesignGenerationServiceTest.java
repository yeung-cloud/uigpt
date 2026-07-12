package top.uigpt.service;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import top.uigpt.billing.ImageGenerationPointCosts;
import top.uigpt.dto.home.HomeDesignGenerationJobDto;
import top.uigpt.dto.home.HomeGenerationRequest;
import top.uigpt.entity.HomeDesignGenerationItem;
import top.uigpt.entity.HomeDesignGenerationJob;
import top.uigpt.entity.HomeDesignProject;
import top.uigpt.entity.HomeDesignRoom;
import top.uigpt.entity.User;
import top.uigpt.repository.HomeDesignGenerationItemRepository;
import top.uigpt.repository.HomeDesignGenerationJobRepository;
import top.uigpt.repository.HomeDesignRoomRepository;
import top.uigpt.repository.UserRepository;

import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class HomeDesignGenerationServiceTest {

    @Mock
    private HomeDesignProjectService projectService;
    @Mock
    private HomeDesignRoomRepository roomRepository;
    @Mock
    private HomeDesignGenerationJobRepository jobRepository;
    @Mock
    private HomeDesignGenerationItemRepository itemRepository;
    @Mock
    private UserRepository userRepository;
    @Mock
    private PointsService pointsService;
    @Mock
    private HomeDesignGenerationRunner generationRunner;
    @Mock
    private ObjectStorageService objectStorageService;

    private HomeDesignGenerationService service;

    @BeforeEach
    void setUp() {
        service =
                new HomeDesignGenerationService(
                        projectService,
                        roomRepository,
                        jobRepository,
                        itemRepository,
                        userRepository,
                        pointsService,
                        generationRunner,
                        objectStorageService);
    }

    @Test
    void submitDeductsOneImageCostForEveryRequestedItem() {
        User alice = new User();
        alice.setId(5L);
        alice.setUsername("alice");
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));

        HomeDesignProject project = new HomeDesignProject();
        project.setId(100L);
        project.setUserId(5L);
        when(projectService.requireProject("alice", 100L)).thenReturn(project);

        HomeDesignRoom r1 = room(1L, 100L);
        HomeDesignRoom r2 = room(2L, 100L);
        when(roomRepository.findAllByProjectIdAndIdIn(eq(100L), any()))
                .thenReturn(List.of(r1, r2));

        when(jobRepository.save(any(HomeDesignGenerationJob.class)))
                .thenAnswer(
                        inv -> {
                            HomeDesignGenerationJob j = inv.getArgument(0);
                            j.setId(50L);
                            return j;
                        });
        when(itemRepository.save(any(HomeDesignGenerationItem.class)))
                .thenAnswer(
                        inv -> {
                            HomeDesignGenerationItem it = inv.getArgument(0);
                            if (it.getId() == null) {
                                it.setId(System.nanoTime());
                            }
                            return it;
                        });
        when(objectStorageService.isReady()).thenReturn(true);

        HomeGenerationRequest request =
                new HomeGenerationRequest(List.of(1L, 2L), true, "DOLLHOUSE", "2K", "16:9");
        HomeDesignGenerationJobDto dto = service.submitGeneration("alice", 100L, request);

        int cost = ImageGenerationPointCosts.forNanoBananaImageSize("2K");
        verify(pointsService).assertAndDeduct(5L, cost * 3, "home_design_generation");
        verify(generationRunner).runJob(50L);
        assertThat(dto.id()).isEqualTo(50L);
        assertThat(dto.status()).isEqualTo("QUEUED");
    }

    @Test
    void cancelRefundsOnlyQueuedItems() {
        User alice = new User();
        alice.setId(5L);
        alice.setUsername("alice");
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));

        HomeDesignProject project = new HomeDesignProject();
        project.setId(100L);
        project.setUserId(5L);
        when(projectService.requireProject("alice", 100L)).thenReturn(project);

        HomeDesignGenerationJob job = new HomeDesignGenerationJob();
        job.setId(50L);
        job.setProjectId(100L);
        job.setUserId(5L);
        job.setStatus("RUNNING");
        when(jobRepository.findByIdAndProjectId(50L, 100L)).thenReturn(Optional.of(job));
        when(jobRepository.save(any())).thenAnswer(inv -> inv.getArgument(0));

        HomeDesignGenerationItem queued = new HomeDesignGenerationItem();
        queued.setId(1L);
        queued.setJobId(50L);
        queued.setStatus("QUEUED");
        queued.setPointsCost(32);
        HomeDesignGenerationItem running = new HomeDesignGenerationItem();
        running.setId(2L);
        running.setJobId(50L);
        running.setStatus("RUNNING");
        running.setPointsCost(32);
        when(itemRepository.findAllByJobIdOrderByIdAsc(50L)).thenReturn(List.of(queued, running));
        when(itemRepository.save(any())).thenAnswer(inv -> inv.getArgument(0));

        service.cancelGeneration("alice", 100L, 50L);

        verify(pointsService).refund(5L, 32, "home_design_generation_cancel");
        ArgumentCaptor<HomeDesignGenerationItem> cap =
                ArgumentCaptor.forClass(HomeDesignGenerationItem.class);
        verify(itemRepository).save(cap.capture());
        assertThat(cap.getValue().getStatus()).isEqualTo("CANCELLED");
        verify(pointsService, never()).refund(eq(5L), eq(64), anyString());
    }

    private static HomeDesignRoom room(long id, long projectId) {
        HomeDesignRoom r = new HomeDesignRoom();
        r.setId(id);
        r.setProjectId(projectId);
        r.setFloorId(1L);
        r.setName("R" + id);
        return r;
    }
}
