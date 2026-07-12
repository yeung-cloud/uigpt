package top.uigpt.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import top.uigpt.dto.home.HomeDesignFloorPatch;
import top.uigpt.dto.home.HomeDesignProjectDetail;
import top.uigpt.dto.home.HomeDesignProjectPatch;
import top.uigpt.dto.home.HomeDesignProjectSummary;
import top.uigpt.dto.home.HomeDesignRoomPatch;
import top.uigpt.entity.HomeDesignFloor;
import top.uigpt.entity.HomeDesignProject;
import top.uigpt.entity.HomeDesignRoom;
import top.uigpt.entity.User;
import top.uigpt.repository.HomeDesignFloorRepository;
import top.uigpt.repository.HomeDesignProjectRepository;
import top.uigpt.repository.HomeDesignRoomRepository;
import top.uigpt.repository.UserRepository;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.List;

@Service
@RequiredArgsConstructor
public class HomeDesignProjectService {

    private static final DateTimeFormatter ISO_LDT = DateTimeFormatter.ISO_LOCAL_DATE_TIME;
    private static final String DEFAULT_LAYOUT_JSON =
            "{\"gridSize\":0.5,\"origin\":{\"x\":0,\"y\":0},\"cells\":[],\"walls\":[],\"doors\":[],\"windows\":[],\"stairs\":[],\"furniture\":[]}";

    private final HomeDesignProjectRepository projectRepository;
    private final HomeDesignFloorRepository floorRepository;
    private final HomeDesignRoomRepository roomRepository;
    private final UserRepository userRepository;
    private final ObjectMapper objectMapper;

    @Transactional(readOnly = true)
    public HomeDesignProject requireProject(String username, long projectId) {
        User user = requireUser(username);
        HomeDesignProject project =
                projectRepository.findById(projectId).orElseThrow(this::notFound);
        if (!user.getId().equals(project.getUserId())) {
            throw notFound();
        }
        return project;
    }

    @Transactional(readOnly = true)
    public List<HomeDesignProjectSummary> listProjects(String username) {
        User user = requireUser(username);
        return projectRepository.findAllByUserIdOrderByUpdatedAtDesc(user.getId()).stream()
                .map(
                        p ->
                                new HomeDesignProjectSummary(
                                        p.getId(),
                                        p.getName(),
                                        format(p.getUpdatedAt()),
                                        p.isUsePublicKnowledge()))
                .toList();
    }

    @Transactional
    public HomeDesignProjectDetail createProject(String username, String name) {
        User user = requireUser(username);
        String n = name == null ? "" : name.strip();
        if (n.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "项目名称不能为空");
        }
        if (n.length() > 128) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "项目名称过长");
        }
        HomeDesignProject project = new HomeDesignProject();
        project.setUserId(user.getId());
        project.setName(n);
        project.setUsePublicKnowledge(true);
        project.setHouseInfoJson("{}");
        project.setGlobalConfigJson("{}");
        HomeDesignProject saved = projectRepository.save(project);

        HomeDesignFloor floor = new HomeDesignFloor();
        floor.setProjectId(saved.getId());
        floor.setSortOrder(0);
        floor.setName("1F");
        floor.setCeilingHeight(new BigDecimal("2.80"));
        floor.setLayoutJson(DEFAULT_LAYOUT_JSON);
        floorRepository.save(floor);

        return toDetail(saved);
    }

    @Transactional(readOnly = true)
    public HomeDesignProjectDetail getProjectDetail(String username, long projectId) {
        return toDetail(requireProject(username, projectId));
    }

    @Transactional
    public HomeDesignProjectDetail patchProject(
            String username, long projectId, HomeDesignProjectPatch patch) {
        HomeDesignProject project = requireProject(username, projectId);
        if (patch == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        if (patch.projectName() != null) {
            String n = patch.projectName().strip();
            if (n.isEmpty()) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "项目名称不能为空");
            }
            if (n.length() > 128) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "项目名称过长");
            }
            project.setName(n);
        }
        if (patch.houseInfo() != null) {
            project.setHouseInfoJson(writeJson(patch.houseInfo()));
        }
        if (patch.globalConfig() != null) {
            project.setGlobalConfigJson(writeJson(patch.globalConfig()));
        }
        if (patch.usePublicKnowledge() != null) {
            project.setUsePublicKnowledge(patch.usePublicKnowledge());
        }
        project.setUpdatedAt(LocalDateTime.now());
        return toDetail(projectRepository.save(project));
    }

    @Transactional
    public HomeDesignProjectDetail patchFloor(
            String username, long projectId, long floorId, HomeDesignFloorPatch patch) {
        requireProject(username, projectId);
        HomeDesignFloor floor =
                floorRepository
                        .findByIdAndProjectId(floorId, projectId)
                        .orElseThrow(this::notFound);
        if (patch == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        if (patch.name() != null) {
            String n = patch.name().strip();
            if (n.isEmpty()) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "楼层名称不能为空");
            }
            floor.setName(n);
        }
        if (patch.ceilingHeight() != null) {
            floor.setCeilingHeight(patch.ceilingHeight());
        }
        if (patch.layout() != null) {
            floor.setLayoutJson(writeJson(patch.layout()));
        }
        floor.setUpdatedAt(LocalDateTime.now());
        floorRepository.save(floor);
        touchProject(projectId);
        return toDetail(requireProject(username, projectId));
    }

    @Transactional
    public HomeDesignProjectDetail addFloor(String username, long projectId, String name) {
        HomeDesignProject project = requireProject(username, projectId);
        List<HomeDesignFloor> existing =
                floorRepository.findAllByProjectIdOrderBySortOrderAsc(projectId);
        int nextOrder = existing.isEmpty() ? 0 : existing.get(existing.size() - 1).getSortOrder() + 1;
        String floorName =
                name == null || name.isBlank() ? ((nextOrder + 1) + "F") : name.strip();
        HomeDesignFloor floor = new HomeDesignFloor();
        floor.setProjectId(project.getId());
        floor.setSortOrder(nextOrder);
        floor.setName(floorName);
        floor.setCeilingHeight(new BigDecimal("2.80"));
        floor.setLayoutJson(DEFAULT_LAYOUT_JSON);
        floorRepository.save(floor);
        touchProject(projectId);
        return toDetail(project);
    }

    @Transactional
    public HomeDesignProjectDetail deleteFloor(String username, long projectId, long floorId) {
        requireProject(username, projectId);
        List<HomeDesignFloor> floors = floorRepository.findAllByProjectIdOrderBySortOrderAsc(projectId);
        if (floors.size() <= 1) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "至少保留一层");
        }
        HomeDesignFloor floor =
                floorRepository.findByIdAndProjectId(floorId, projectId).orElseThrow(this::notFound);
        for (HomeDesignRoom room : roomRepository.findAllByFloorIdOrderByIdAsc(floorId)) {
            roomRepository.delete(room);
        }
        floorRepository.delete(floor);
        touchProject(projectId);
        return toDetail(requireProject(username, projectId));
    }

    @Transactional
    public HomeDesignProjectDetail upsertRoom(
            String username, long projectId, Long roomId, long floorId, HomeDesignRoomPatch patch) {
        requireProject(username, projectId);
        floorRepository.findByIdAndProjectId(floorId, projectId).orElseThrow(this::notFound);
        if (patch == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        HomeDesignRoom room;
        if (roomId == null) {
            room = new HomeDesignRoom();
            room.setProjectId(projectId);
            room.setFloorId(floorId);
            String n = patch.name() == null ? "" : patch.name().strip();
            if (n.isEmpty()) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "房间名称不能为空");
            }
            room.setName(n);
        } else {
            room =
                    roomRepository
                            .findByIdAndProjectId(roomId, projectId)
                            .orElseThrow(this::notFound);
            if (patch.name() != null) {
                String n = patch.name().strip();
                if (n.isEmpty()) {
                    throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "房间名称不能为空");
                }
                room.setName(n);
            }
            room.setFloorId(floorId);
        }
        if (patch.roomType() != null) {
            room.setRoomType(blankToNull(patch.roomType()));
        }
        if (patch.polygon() != null) {
            room.setPolygonJson(writeJson(patch.polygon()));
        }
        if (patch.config() != null) {
            room.setConfigJson(writeJson(patch.config()));
        }
        if (patch.specialRequirements() != null) {
            room.setSpecialRequirements(blankToNull(patch.specialRequirements()));
        }
        room.setUpdatedAt(LocalDateTime.now());
        roomRepository.save(room);
        touchProject(projectId);
        return toDetail(requireProject(username, projectId));
    }

    @Transactional
    public HomeDesignProjectDetail deleteRoom(String username, long projectId, long roomId) {
        requireProject(username, projectId);
        HomeDesignRoom room =
                roomRepository.findByIdAndProjectId(roomId, projectId).orElseThrow(this::notFound);
        roomRepository.delete(room);
        touchProject(projectId);
        return toDetail(requireProject(username, projectId));
    }

    private void touchProject(long projectId) {
        projectRepository
                .findById(projectId)
                .ifPresent(
                        p -> {
                            p.setUpdatedAt(LocalDateTime.now());
                            projectRepository.save(p);
                        });
    }

    private HomeDesignProjectDetail toDetail(HomeDesignProject project) {
        List<HomeDesignFloor> floors =
                floorRepository.findAllByProjectIdOrderBySortOrderAsc(project.getId());
        List<HomeDesignRoom> rooms =
                roomRepository.findAllByProjectIdOrderByIdAsc(project.getId());
        return new HomeDesignProjectDetail(
                project.getId(),
                project.getName(),
                readJson(project.getHouseInfoJson()),
                readJson(project.getGlobalConfigJson()),
                project.isUsePublicKnowledge(),
                format(project.getCreatedAt()),
                format(project.getUpdatedAt()),
                floors.stream().map(this::toFloorDto).toList(),
                rooms.stream().map(this::toRoomDto).toList());
    }

    private HomeDesignProjectDetail.HomeDesignFloorDto toFloorDto(HomeDesignFloor f) {
        return new HomeDesignProjectDetail.HomeDesignFloorDto(
                f.getId(),
                f.getSortOrder(),
                f.getName(),
                f.getCeilingHeight(),
                readJson(f.getLayoutJson()),
                format(f.getUpdatedAt()));
    }

    private HomeDesignProjectDetail.HomeDesignRoomDto toRoomDto(HomeDesignRoom r) {
        return new HomeDesignProjectDetail.HomeDesignRoomDto(
                r.getId(),
                r.getFloorId(),
                r.getName(),
                r.getRoomType(),
                readJson(r.getPolygonJson()),
                readJson(r.getConfigJson()),
                r.getSpecialRequirements(),
                r.getCurrentItemId(),
                format(r.getUpdatedAt()));
    }

    private JsonNode readJson(String raw) {
        if (raw == null || raw.isBlank()) {
            return objectMapper.createObjectNode();
        }
        try {
            return objectMapper.readTree(raw);
        } catch (Exception e) {
            return objectMapper.createObjectNode();
        }
    }

    private String writeJson(JsonNode node) {
        if (node == null || node.isNull()) {
            return "{}";
        }
        try {
            return objectMapper.writeValueAsString(node);
        } catch (Exception e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "JSON 无效");
        }
    }

    private User requireUser(String username) {
        if (username == null || username.isBlank()) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录");
        }
        return userRepository
                .findByUsername(username.strip())
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "未登录"));
    }

    private ResponseStatusException notFound() {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, "项目不存在");
    }

    private static String format(LocalDateTime t) {
        return t == null ? "" : ISO_LDT.format(t);
    }

    private static String blankToNull(String s) {
        if (s == null || s.isBlank()) {
            return null;
        }
        return s.strip();
    }
}
