-- =============================================================================
-- uigpt：增量补齐列 / 索引（与 docs/schema-mysql.sql、JPA 实体一致）
-- MySQL 8.x，在 mysql 客户端或 Navicat 等工具中执行整段即可。
-- 可重复执行：已存在的列或索引会自动跳过。
--
-- -----------------------------------------------------------------------------
-- 【与当前后端一致的增量字段一览】执行本文件后即可消除类似错误：
--   Unknown column 'pinned_at' / 'is_favorite' / ...
--
--   表 users
--     · real_name          VARCHAR(64) NULL
--     · phone              VARCHAR(20) NULL  + 唯一索引 uk_users_phone
--     · privilege          TINYINT NOT NULL DEFAULT 0（缺列会报 Unknown column privilege）
--     · points             INT NOT NULL DEFAULT 0
--     · points_bonus       INT NOT NULL DEFAULT 0
--     · points_refill_date DATE NULL
--
--   表 chat_conversations
--     · session_memory     MEDIUMTEXT NULL    （会话记忆摘要）
--     · pinned_at          DATETIME NULL      （侧栏置顶时间；缺此列会触发 InvalidDataAccessResourceUsageException）
--     · studio_channel     VARCHAR(32) NULL   （工作台归档 image-studio / video-studio；缺列会报 Unknown column studio_channel）
--     · uk_conv_user_studio (user_id, studio_channel) 唯一索引
--
--   表 chat_models
--     · api_key_cipher     MEDIUMTEXT NULL    （模型专用 Key 密文）
--     · base_url           VARCHAR(512) NULL   （对话网关，含 /v1；API易 高级模型用）
--
--   表 chat_conversation_images（若不存在则 CREATE；若表已有则仅补列）
--     · 整表见下文 CREATE TABLE IF NOT EXISTS
--     · user_id            BIGINT NOT NULL（从会话回填；删会话后收藏图仍归属用户）
--     · conversation_id    可 NULL（删会话后收藏图解绑会话，MinIO 对象保留）
--     · is_favorite        TINYINT NOT NULL DEFAULT 0  （图片收藏）
--
--   表 knowledge_bases（新增）
--     · 公共/私有知识库一级实体；迁移会插入 is_public=1 的「公共知识库」
--
--   表 prompt_templates（新增）
--     · 全局提示词；缺表会报 Table 'uigpt.prompt_templates' doesn't exist
--
--   表 knowledge_documents
--     · knowledge_base_id  BIGINT NOT NULL  （归属知识库；旧文档归属公共库）
--     · idx_knowledge_base_created (knowledge_base_id, created_at)
--
--   表 home_design_projects / floors / rooms / generation_jobs / generation_items（新增）
--     · AI 全屋设计草稿与后台生成任务
--
-- 若只想立刻修复 pinned_at，也可在选对库后单独执行（session_memory 已存在时用 AFTER session_memory；
-- 若没有 session_memory，可改为 AFTER title）：
--   ALTER TABLE chat_conversations ADD COLUMN pinned_at DATETIME NULL COMMENT '置顶时间' AFTER title;
--
-- 使用前请修改库名（若你不是 uigpt）：
USE uigpt;

-- -----------------------------------------------------------------------------
-- users：姓名、手机号、手机号唯一索引（忘记密码等依赖 phone + created_at）
-- 若 ADD UNIQUE 失败，请先检查是否存在重复 phone 或非 NULL 重复：
--   SELECT phone, COUNT(*) c FROM users WHERE phone IS NOT NULL AND phone <> '' GROUP BY phone HAVING c > 1;
-- -----------------------------------------------------------------------------

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'real_name') = 0,
    'ALTER TABLE users ADD COLUMN real_name VARCHAR(64) DEFAULT NULL COMMENT ''姓名'' AFTER username',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'phone') = 0,
    'ALTER TABLE users ADD COLUMN phone VARCHAR(20) DEFAULT NULL COMMENT ''手机号'' AFTER real_name',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.STATISTICS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND INDEX_NAME = 'uk_users_phone') = 0,
    'ALTER TABLE users ADD UNIQUE KEY uk_users_phone (phone)',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

-- -----------------------------------------------------------------------------
-- users：角色 privilege（须先于 points 列的 AFTER privilege 语义；仅用 INFORMATION_SCHEMA 判存）
-- -----------------------------------------------------------------------------

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'privilege') = 0,
    'ALTER TABLE users ADD COLUMN privilege TINYINT NOT NULL DEFAULT 0 COMMENT ''0普通 1付费 2超级管理'' AFTER status',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

-- -----------------------------------------------------------------------------
-- users：积分 points / points_bonus / points_refill_date（依赖上节 privilege 已存在）
-- -----------------------------------------------------------------------------

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'points') = 0,
    'ALTER TABLE users ADD COLUMN points INT NOT NULL DEFAULT 0 COMMENT ''当前可用积分'' AFTER privilege',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'points_bonus') = 0,
    'ALTER TABLE users ADD COLUMN points_bonus INT NOT NULL DEFAULT 0 COMMENT ''管理员日配额加项'' AFTER points',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'points_refill_date') = 0,
    'ALTER TABLE users ADD COLUMN points_refill_date DATE NULL COMMENT ''上海日历：上次日重置'' AFTER points_bonus',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

-- -----------------------------------------------------------------------------
-- chat_conversations：会话级记忆摘要
-- -----------------------------------------------------------------------------

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_conversations' AND COLUMN_NAME = 'session_memory') = 0,
    'ALTER TABLE chat_conversations ADD COLUMN session_memory MEDIUMTEXT NULL COMMENT ''会话级记忆摘要'' AFTER title',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

-- -----------------------------------------------------------------------------
-- chat_models：单模型 API Key 密文（空则用全局配置）
-- -----------------------------------------------------------------------------

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_models' AND COLUMN_NAME = 'api_key_cipher') = 0,
    'ALTER TABLE chat_models ADD COLUMN api_key_cipher MEDIUMTEXT NULL COMMENT ''模型专用 API Key AES-GCM 密文 Base64'' AFTER sort_order',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

-- -----------------------------------------------------------------------------
-- chat_models：可选独立对话网关（与全局 uigpt.ai.base-url 分离，便于 API易 等中转）
-- -----------------------------------------------------------------------------

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_models' AND COLUMN_NAME = 'base_url') = 0,
    'ALTER TABLE chat_models ADD COLUMN base_url VARCHAR(512) DEFAULT NULL COMMENT ''OpenAI 兼容对话 Base URL（须含 /v1），空则用全局 AI_BASE_URL'' AFTER api_key_cipher',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

-- -----------------------------------------------------------------------------
-- chat_conversations：会话置顶（侧栏排序）
-- -----------------------------------------------------------------------------

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_conversations' AND COLUMN_NAME = 'pinned_at') = 0,
    'ALTER TABLE chat_conversations ADD COLUMN pinned_at DATETIME NULL COMMENT ''置顶时间'' AFTER session_memory',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

-- -----------------------------------------------------------------------------
-- chat_conversations：工作台归档 channel（图片/视频创作会话绑定）
-- -----------------------------------------------------------------------------

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_conversations' AND COLUMN_NAME = 'studio_channel') = 0,
    'ALTER TABLE chat_conversations ADD COLUMN studio_channel VARCHAR(32) NULL COMMENT ''image-studio / video-studio''',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.STATISTICS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_conversations' AND INDEX_NAME = 'uk_conv_user_studio') = 0,
    'ALTER TABLE chat_conversations ADD UNIQUE KEY uk_conv_user_studio (user_id, studio_channel)',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

-- -----------------------------------------------------------------------------
-- chat_conversation_images：会话生成图元数据（对象存储）
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS chat_conversation_images (
  id                 BIGINT       NOT NULL AUTO_INCREMENT,
  conversation_id    BIGINT                DEFAULT NULL COMMENT '所属会话；删除会话后收藏图此项为空',
  user_id            BIGINT       NOT NULL COMMENT '所有者',
  message_sort_order INT          NOT NULL COMMENT '对应 chat_messages.sort_order',
  skill_id           VARCHAR(32)  NOT NULL COMMENT '技能 id：mockup / wireframe / retouch 等',
  object_key         VARCHAR(512) NOT NULL COMMENT '桶内对象键',
  image_url          VARCHAR(1024) NOT NULL COMMENT '浏览器可访问完整 URL',
  is_favorite        TINYINT      NOT NULL DEFAULT 0 COMMENT '1 收藏',
  created_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_conv_img_conv_created (conversation_id, created_at),
  KEY idx_conv_img_conv_sort (conversation_id, message_sort_order),
  KEY idx_conv_img_user_created (user_id, created_at),
  CONSTRAINT fk_conv_img_conv FOREIGN KEY (conversation_id) REFERENCES chat_conversations (id) ON DELETE CASCADE,
  CONSTRAINT fk_conv_img_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='会话生成图';

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_conversation_images' AND COLUMN_NAME = 'is_favorite') = 0,
    'ALTER TABLE chat_conversation_images ADD COLUMN is_favorite TINYINT NOT NULL DEFAULT 0 COMMENT ''1 收藏'' AFTER image_url',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

-- -----------------------------------------------------------------------------
-- chat_conversation_images：user_id + conversation_id 可空（删会话：未收藏删 MinIO；收藏保留）
-- 已有表时执行：补 user_id → 删会话外键 → conversation_id 置可空 → 重建外键与用户外键
-- -----------------------------------------------------------------------------

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_conversation_images' AND COLUMN_NAME = 'user_id') = 0,
    'ALTER TABLE chat_conversation_images ADD COLUMN user_id BIGINT NULL COMMENT ''所有者'' AFTER conversation_id',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

UPDATE chat_conversation_images i
INNER JOIN chat_conversations c ON i.conversation_id = c.id
SET i.user_id = c.user_id
WHERE i.user_id IS NULL;

DELETE FROM chat_conversation_images WHERE user_id IS NULL;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_conversation_images'
       AND COLUMN_NAME = 'user_id' AND IS_NULLABLE = 'YES'),
    'ALTER TABLE chat_conversation_images MODIFY COLUMN user_id BIGINT NOT NULL COMMENT ''所有者''',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @fk_conv := (
  SELECT CONSTRAINT_NAME FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'chat_conversation_images'
    AND COLUMN_NAME = 'conversation_id'
    AND REFERENCED_TABLE_NAME = 'chat_conversations'
  LIMIT 1
);
SET @sql := IF(
  @fk_conv IS NOT NULL,
  CONCAT('ALTER TABLE chat_conversation_images DROP FOREIGN KEY `', @fk_conv, '`'),
  'SELECT 1'
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_conversation_images'
       AND COLUMN_NAME = 'conversation_id' AND IS_NULLABLE = 'NO'),
    'ALTER TABLE chat_conversation_images MODIFY COLUMN conversation_id BIGINT NULL COMMENT ''所属会话；收藏 orphan 为空''',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_conversation_images' AND CONSTRAINT_NAME = 'fk_conv_img_conv') = 0,
    'ALTER TABLE chat_conversation_images ADD CONSTRAINT fk_conv_img_conv FOREIGN KEY (conversation_id) REFERENCES chat_conversations (id) ON DELETE CASCADE',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_conversation_images' AND CONSTRAINT_NAME = 'fk_conv_img_user') = 0,
    'ALTER TABLE chat_conversation_images ADD CONSTRAINT fk_conv_img_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.STATISTICS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'chat_conversation_images' AND INDEX_NAME = 'idx_conv_img_user_created') = 0,
    'ALTER TABLE chat_conversation_images ADD KEY idx_conv_img_user_created (user_id, created_at)',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

-- -----------------------------------------------------------------------------
-- 知识库一级实体 knowledge_bases + knowledge_documents.knowledge_base_id
-- -----------------------------------------------------------------------------

-- 全局提示词（提示词菜单 /api/prompts）
CREATE TABLE IF NOT EXISTS prompt_templates (
  id         BIGINT       NOT NULL AUTO_INCREMENT,
  title      VARCHAR(512) NOT NULL,
  body       MEDIUMTEXT   NOT NULL,
  created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_prompt_templates_updated (updated_at DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='全局提示词';

CREATE TABLE IF NOT EXISTS knowledge_bases (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT NULL COMMENT '私有库所有者；公共库为空',
  name VARCHAR(128) NOT NULL,
  description VARCHAR(1000) DEFAULT NULL,
  is_public TINYINT(1) NOT NULL DEFAULT 0 COMMENT '1=公共库 0=私有库',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_kb_user_name (user_id, name),
  KEY idx_kb_public (is_public)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'knowledge_bases' AND CONSTRAINT_NAME = 'fk_kb_user') = 0,
    'ALTER TABLE knowledge_bases ADD CONSTRAINT fk_kb_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

INSERT INTO knowledge_bases (user_id, name, description, is_public)
SELECT NULL, '公共知识库', '系统公共知识库', 1
FROM DUAL
WHERE NOT EXISTS (SELECT 1 FROM knowledge_bases WHERE is_public = 1 LIMIT 1);

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'knowledge_documents' AND COLUMN_NAME = 'knowledge_base_id') = 0,
    'ALTER TABLE knowledge_documents ADD COLUMN knowledge_base_id BIGINT NULL COMMENT ''所属知识库'' AFTER id',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

UPDATE knowledge_documents d
SET d.knowledge_base_id = (
  SELECT b.id FROM knowledge_bases b WHERE b.is_public = 1 ORDER BY b.id ASC LIMIT 1
)
WHERE d.knowledge_base_id IS NULL;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'knowledge_documents'
       AND COLUMN_NAME = 'knowledge_base_id' AND IS_NULLABLE = 'YES') > 0,
    'ALTER TABLE knowledge_documents MODIFY COLUMN knowledge_base_id BIGINT NOT NULL COMMENT ''所属知识库''',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.STATISTICS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'knowledge_documents' AND INDEX_NAME = 'idx_knowledge_base_created') = 0,
    'ALTER TABLE knowledge_documents ADD KEY idx_knowledge_base_created (knowledge_base_id, created_at)',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'knowledge_documents' AND CONSTRAINT_NAME = 'fk_knowledge_docs_base') = 0,
    'ALTER TABLE knowledge_documents ADD CONSTRAINT fk_knowledge_docs_base FOREIGN KEY (knowledge_base_id) REFERENCES knowledge_bases (id) ON DELETE CASCADE',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

-- -----------------------------------------------------------------------------
-- AI 全屋设计表（可重复执行）
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS home_design_projects (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT NOT NULL,
  name VARCHAR(128) NOT NULL,
  house_info_json MEDIUMTEXT NULL,
  global_config_json MEDIUMTEXT NULL,
  use_public_knowledge TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_home_design_projects_user_updated (user_id, updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'home_design_projects' AND CONSTRAINT_NAME = 'fk_home_design_projects_user') = 0,
    'ALTER TABLE home_design_projects ADD CONSTRAINT fk_home_design_projects_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

CREATE TABLE IF NOT EXISTS home_design_floors (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  project_id BIGINT NOT NULL,
  sort_order INT NOT NULL DEFAULT 0,
  name VARCHAR(64) NOT NULL,
  ceiling_height DECIMAL(6,2) NULL DEFAULT 2.80,
  layout_json MEDIUMTEXT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_home_design_floors_project_sort (project_id, sort_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'home_design_floors' AND CONSTRAINT_NAME = 'fk_home_design_floors_project') = 0,
    'ALTER TABLE home_design_floors ADD CONSTRAINT fk_home_design_floors_project FOREIGN KEY (project_id) REFERENCES home_design_projects (id) ON DELETE CASCADE',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

CREATE TABLE IF NOT EXISTS home_design_rooms (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  project_id BIGINT NOT NULL,
  floor_id BIGINT NOT NULL,
  name VARCHAR(128) NOT NULL,
  room_type VARCHAR(64) NULL,
  polygon_json MEDIUMTEXT NULL,
  config_json MEDIUMTEXT NULL,
  special_requirements MEDIUMTEXT NULL,
  current_item_id BIGINT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_home_design_rooms_project (project_id),
  KEY idx_home_design_rooms_floor (floor_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'home_design_rooms' AND CONSTRAINT_NAME = 'fk_home_design_rooms_project') = 0,
    'ALTER TABLE home_design_rooms ADD CONSTRAINT fk_home_design_rooms_project FOREIGN KEY (project_id) REFERENCES home_design_projects (id) ON DELETE CASCADE',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'home_design_rooms' AND CONSTRAINT_NAME = 'fk_home_design_rooms_floor') = 0,
    'ALTER TABLE home_design_rooms ADD CONSTRAINT fk_home_design_rooms_floor FOREIGN KEY (floor_id) REFERENCES home_design_floors (id) ON DELETE CASCADE',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

CREATE TABLE IF NOT EXISTS home_design_generation_jobs (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  project_id BIGINT NOT NULL,
  user_id BIGINT NOT NULL,
  status VARCHAR(32) NOT NULL DEFAULT 'QUEUED',
  cancel_requested TINYINT(1) NOT NULL DEFAULT 0,
  request_json MEDIUMTEXT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_home_design_jobs_project_created (project_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'home_design_generation_jobs' AND CONSTRAINT_NAME = 'fk_home_design_jobs_project') = 0,
    'ALTER TABLE home_design_generation_jobs ADD CONSTRAINT fk_home_design_jobs_project FOREIGN KEY (project_id) REFERENCES home_design_projects (id) ON DELETE CASCADE',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'home_design_generation_jobs' AND CONSTRAINT_NAME = 'fk_home_design_jobs_user') = 0,
    'ALTER TABLE home_design_generation_jobs ADD CONSTRAINT fk_home_design_jobs_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

CREATE TABLE IF NOT EXISTS home_design_generation_items (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  job_id BIGINT NOT NULL,
  room_id BIGINT NULL,
  source_item_id BIGINT NULL COMMENT '严格编辑的来源生成项',
  item_type VARCHAR(32) NOT NULL,
  status VARCHAR(32) NOT NULL DEFAULT 'QUEUED',
  progress_percent INT NOT NULL DEFAULT 0 COMMENT '本地生成阶段进度 0-100',
  points_cost INT NOT NULL DEFAULT 0,
  error_message VARCHAR(1000) NULL,
  object_key VARCHAR(512) NULL,
  image_url VARCHAR(1024) NULL,
  mime_type VARCHAR(64) NULL,
  selected_current TINYINT(1) NOT NULL DEFAULT 0,
  birds_eye_view VARCHAR(32) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_home_design_items_job (job_id),
  KEY idx_home_design_items_room (room_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'home_design_generation_items' AND COLUMN_NAME = 'source_item_id') = 0,
    'ALTER TABLE home_design_generation_items ADD COLUMN source_item_id BIGINT NULL COMMENT ''严格编辑的来源生成项'' AFTER room_id',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'home_design_generation_items' AND COLUMN_NAME = 'progress_percent') = 0,
    'ALTER TABLE home_design_generation_items ADD COLUMN progress_percent INT NOT NULL DEFAULT 0 COMMENT ''本地生成阶段进度 0-100'' AFTER status',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;

SET @sql := (
  SELECT IF(
    (SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'home_design_generation_items' AND CONSTRAINT_NAME = 'fk_home_design_items_job') = 0,
    'ALTER TABLE home_design_generation_items ADD CONSTRAINT fk_home_design_items_job FOREIGN KEY (job_id) REFERENCES home_design_generation_jobs (id) ON DELETE CASCADE',
    'SELECT 1'
  )
);
PREPARE _stmt FROM @sql;
EXECUTE _stmt;
DEALLOCATE PREPARE _stmt;
