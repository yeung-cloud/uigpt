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
import top.uigpt.imagestudio.orchestration.ImageToolExecutor;
import top.uigpt.repository.HomeDesignGenerationItemRepository;
import top.uigpt.repository.HomeDesignGenerationJobRepository;
import top.uigpt.repository.HomeDesignRoomRepository;
import top.uigpt.repository.UserRepository;

import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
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
    @Mock
    private ImageToolExecutor imageToolExecutor;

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
                        objectStorageService,
                        imageToolExecutor);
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
        assertThat(dto.items()).allSatisfy(item -> assertThat(item.progressPercent()).isZero());
    }

    @Test
    void submitDefersRunJobUntilAfterCommitWhenTransactionActive() {
        User alice = new User();
        alice.setId(5L);
        alice.setUsername("alice");
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));

        HomeDesignProject project = new HomeDesignProject();
        project.setId(100L);
        project.setUserId(5L);
        when(projectService.requireProject("alice", 100L)).thenReturn(project);

        HomeDesignRoom r1 = room(1L, 100L);
        when(roomRepository.findAllByProjectIdAndIdIn(eq(100L), any())).thenReturn(List.of(r1));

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
                                it.setId(7L);
                            }
                            return it;
                        });
        when(objectStorageService.isReady()).thenReturn(true);

        org.springframework.transaction.support.TransactionSynchronizationManager.initSynchronization();
        try {
            HomeGenerationRequest request =
                    new HomeGenerationRequest(List.of(1L), false, null, "2K", "16:9");
            service.submitGeneration("alice", 100L, request);

            verify(generationRunner, never()).runJob(anyLong());

            for (org.springframework.transaction.support.TransactionSynchronization sync :
                    org.springframework.transaction.support.TransactionSynchronizationManager
                            .getSynchronizations()) {
                sync.afterCommit();
            }
            verify(generationRunner).runJob(50L);
        } finally {
            org.springframework.transaction.support.TransactionSynchronizationManager
                    .clearSynchronization();
        }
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

    @Test
    void latestActiveJobKeepsPerItemProgressAvailableAfterPageReload() {
        HomeDesignProject project = new HomeDesignProject();
        project.setId(100L);
        when(projectService.requireProject("alice", 100L)).thenReturn(project);
        HomeDesignGenerationJob job = new HomeDesignGenerationJob();
        job.setId(50L);
        job.setProjectId(100L);
        job.setStatus("RUNNING");
        when(jobRepository.findFirstByProjectIdAndStatusInOrderByCreatedAtDesc(
                        100L, List.of("QUEUED", "RUNNING")))
                .thenReturn(Optional.of(job));
        HomeDesignGenerationItem item = new HomeDesignGenerationItem();
        item.setId(9L);
        item.setJobId(50L);
        item.setStatus("RUNNING");
        item.setProgressPercent(35);
        when(itemRepository.findAllByJobIdOrderByIdAsc(50L)).thenReturn(List.of(item));

        HomeDesignGenerationJobDto dto = service.getLatestActiveJob("alice", 100L);

        assertThat(dto).isNotNull();
        assertThat(dto.id()).isEqualTo(50L);
        assertThat(dto.items()).singleElement().satisfies(i -> assertThat(i.progressPercent()).isEqualTo(35));
    }

    @Test
    void strictEditCreatesNewHistoryItemWithoutSelectingCurrent() {
        User alice = new User();
        alice.setId(5L);
        alice.setUsername("alice");
        when(userRepository.findByUsername("alice")).thenReturn(Optional.of(alice));

        HomeDesignProject project = new HomeDesignProject();
        project.setId(100L);
        project.setUserId(5L);
        when(projectService.requireProject("alice", 100L)).thenReturn(project);

        HomeDesignGenerationJob sourceJob = new HomeDesignGenerationJob();
        sourceJob.setId(50L);
        sourceJob.setProjectId(100L);
        sourceJob.setUserId(5L);
        when(jobRepository.findByIdAndProjectId(50L, 100L)).thenReturn(Optional.of(sourceJob));

        HomeDesignGenerationItem source = new HomeDesignGenerationItem();
        source.setId(7L);
        source.setJobId(50L);
        source.setRoomId(3L);
        source.setItemType("ROOM");
        source.setStatus("SUCCEEDED");
        source.setObjectKey("cos/key.png");
        source.setImageUrl("https://cdn/x.png");
        source.setMimeType("image/png");
        source.setSelectedCurrent(true);
        source.setPointsCost(32);
        when(itemRepository.findById(7L)).thenReturn(Optional.of(source));
        when(objectStorageService.isReady()).thenReturn(true);
        when(objectStorageService.getObjectBytes("cos/key.png")).thenReturn(new byte[] {(byte) 0x89, 'P', 'N', 'G'});
        when(imageToolExecutor.nanoBananaEditImages(anyString(), any(), anyString(), anyString()))
                .thenReturn(new byte[] {(byte) 0xff, (byte) 0xd8, (byte) 0xff});
        when(objectStorageService.putStudioObject(eq(5L), anyString(), any(), anyLong(), anyString()))
                .thenReturn("cos/edited.jpg");
        when(objectStorageService.browserReadableUrl("cos/edited.jpg")).thenReturn("https://cdn/edited.jpg");

        when(jobRepository.save(any())).thenAnswer(inv -> {
            HomeDesignGenerationJob j = inv.getArgument(0);
            if (j.getId() == null) {
                j.setId(99L);
            }
            return j;
        });
        when(itemRepository.save(any())).thenAnswer(inv -> {
            HomeDesignGenerationItem it = inv.getArgument(0);
            if (it.getId() == null) {
                it.setId(88L);
            }
            return it;
        });

        var dto =
                service.strictEditItem(
                        "alice", 100L, 7L, "把窗帘改成米色", "2K", "16:9");

        int cost = ImageGenerationPointCosts.forNanoBananaImageSize("2K");
        verify(pointsService).assertAndDeduct(5L, cost, "home_design_strict_edit");
        assertThat(dto.id()).isEqualTo(88L);
        assertThat(dto.roomId()).isEqualTo(3L);
        assertThat(dto.sourceItemId()).isEqualTo(7L);
        assertThat(dto.status()).isEqualTo("SUCCEEDED");
        assertThat(dto.selectedCurrent()).isFalse();
        assertThat(dto.imageUrl()).isEqualTo("https://cdn/edited.jpg");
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
