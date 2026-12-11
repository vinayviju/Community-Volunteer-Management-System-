-- MySQL dump 10.13  Distrib 8.0.45, for Win64 (x86_64)
--
-- Host: localhost    Database: volunteer_management
-- ------------------------------------------------------
-- Server version	8.0.45

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!50503 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;

--
-- Table structure for table `applications`
--

DROP TABLE IF EXISTS `applications`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `applications` (
  `id` int NOT NULL AUTO_INCREMENT,
  `event_id` int NOT NULL,
  `volunteer_id` int NOT NULL,
  `status` varchar(20) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `applied_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `event_id` (`event_id`),
  KEY `volunteer_id` (`volunteer_id`),
  CONSTRAINT `applications_ibfk_1` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`),
  CONSTRAINT `applications_ibfk_2` FOREIGN KEY (`volunteer_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=4 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `applications`
--

LOCK TABLES `applications` WRITE;
/*!40000 ALTER TABLE `applications` DISABLE KEYS */;
INSERT INTO `applications` VALUES (1,1,5,'Pending','2026-11-16 09:21:16'),(2,1,10,'Pending','2026-12-08 09:30:03'),(3,2,10,'Pending','2026-12-08 09:30:07');
/*!40000 ALTER TABLE `applications` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `assignment_proposals`
--

DROP TABLE IF EXISTS `assignment_proposals`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `assignment_proposals` (
  `id` int NOT NULL AUTO_INCREMENT,
  `event_id` int NOT NULL,
  `volunteer_id` int NOT NULL,
  `task_name` varchar(150) COLLATE utf8mb4_unicode_ci NOT NULL,
  `score` int NOT NULL,
  `status` varchar(20) COLLATE utf8mb4_unicode_ci NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_proposal_event_volunteer` (`event_id`,`volunteer_id`),
  KEY `volunteer_id` (`volunteer_id`),
  KEY `ix_assignment_proposals_event_id` (`event_id`),
  CONSTRAINT `assignment_proposals_ibfk_1` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`),
  CONSTRAINT `assignment_proposals_ibfk_2` FOREIGN KEY (`volunteer_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `assignment_proposals`
--

LOCK TABLES `assignment_proposals` WRITE;
/*!40000 ALTER TABLE `assignment_proposals` DISABLE KEYS */;
/*!40000 ALTER TABLE `assignment_proposals` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `assignments`
--

DROP TABLE IF EXISTS `assignments`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `assignments` (
  `id` int NOT NULL AUTO_INCREMENT,
  `event_id` int NOT NULL,
  `volunteer_id` int NOT NULL,
  `role` varchar(100) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `assigned_at` datetime DEFAULT NULL,
  `confirmed` int DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `event_id` (`event_id`),
  KEY `volunteer_id` (`volunteer_id`),
  CONSTRAINT `assignments_ibfk_1` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`),
  CONSTRAINT `assignments_ibfk_2` FOREIGN KEY (`volunteer_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `assignments`
--

LOCK TABLES `assignments` WRITE;
/*!40000 ALTER TABLE `assignments` DISABLE KEYS */;
INSERT INTO `assignments` VALUES (1,2,9,'Food Distribution','2026-11-30 19:13:27',0),(2,2,12,'General volunteer','2026-12-01 05:48:21',0);
/*!40000 ALTER TABLE `assignments` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `attendance`
--

DROP TABLE IF EXISTS `attendance`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `attendance` (
  `id` int NOT NULL AUTO_INCREMENT,
  `assignment_id` int NOT NULL,
  `status` varchar(20) COLLATE utf8mb4_unicode_ci NOT NULL,
  `recorded_at` datetime NOT NULL,
  `recorded_by` int NOT NULL,
  `check_in_at` datetime DEFAULT NULL,
  `check_out_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `assignment_id` (`assignment_id`),
  KEY `recorded_by` (`recorded_by`),
  CONSTRAINT `attendance_ibfk_1` FOREIGN KEY (`assignment_id`) REFERENCES `assignments` (`id`),
  CONSTRAINT `attendance_ibfk_2` FOREIGN KEY (`recorded_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `attendance`
--

LOCK TABLES `attendance` WRITE;
/*!40000 ALTER TABLE `attendance` DISABLE KEYS */;
/*!40000 ALTER TABLE `attendance` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `attendance_audit`
--

DROP TABLE IF EXISTS `attendance_audit`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `attendance_audit` (
  `id` int NOT NULL AUTO_INCREMENT,
  `attendance_id` int NOT NULL,
  `assignment_id` int NOT NULL,
  `event_id` int NOT NULL,
  `volunteer_id` int NOT NULL,
  `changed_by` int NOT NULL,
  `action` varchar(30) COLLATE utf8mb4_unicode_ci NOT NULL,
  `previous_status` varchar(20) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `new_status` varchar(20) COLLATE utf8mb4_unicode_ci NOT NULL,
  `created_at` datetime NOT NULL,
  PRIMARY KEY (`id`),
  KEY `changed_by` (`changed_by`),
  KEY `ix_attendance_audit_event_id` (`event_id`),
  KEY `ix_attendance_audit_volunteer_id` (`volunteer_id`),
  KEY `ix_attendance_audit_attendance_id` (`attendance_id`),
  KEY `ix_attendance_audit_assignment_id` (`assignment_id`),
  CONSTRAINT `attendance_audit_ibfk_1` FOREIGN KEY (`attendance_id`) REFERENCES `attendance` (`id`),
  CONSTRAINT `attendance_audit_ibfk_2` FOREIGN KEY (`assignment_id`) REFERENCES `assignments` (`id`),
  CONSTRAINT `attendance_audit_ibfk_3` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`),
  CONSTRAINT `attendance_audit_ibfk_4` FOREIGN KEY (`volunteer_id`) REFERENCES `users` (`id`),
  CONSTRAINT `attendance_audit_ibfk_5` FOREIGN KEY (`changed_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `attendance_audit`
--

LOCK TABLES `attendance_audit` WRITE;
/*!40000 ALTER TABLE `attendance_audit` DISABLE KEYS */;
/*!40000 ALTER TABLE `attendance_audit` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `event_invitations`
--

DROP TABLE IF EXISTS `event_invitations`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `event_invitations` (
  `id` int NOT NULL AUTO_INCREMENT,
  `event_id` int NOT NULL,
  `volunteer_id` int NOT NULL,
  `assignment_id` int DEFAULT NULL,
  `task_name` varchar(150) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `rank` int NOT NULL,
  `token_hash` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `status` varchar(20) COLLATE utf8mb4_unicode_ci NOT NULL,
  `expires_at` datetime DEFAULT NULL,
  `delivery_status` varchar(20) COLLATE utf8mb4_unicode_ci NOT NULL,
  `created_at` datetime NOT NULL,
  `responded_at` datetime DEFAULT NULL,
  `match_score` float DEFAULT NULL,
  `score_breakdown` text COLLATE utf8mb4_unicode_ci,
  `sent_at` datetime DEFAULT NULL,
  `dispatch_started_at` datetime DEFAULT NULL,
  `delivery_attempts` int NOT NULL DEFAULT '0',
  `next_attempt_at` datetime DEFAULT NULL,
  `last_delivery_error` varchar(200) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `token_nonce` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_invitation_event_volunteer` (`event_id`,`volunteer_id`),
  UNIQUE KEY `token_hash` (`token_hash`),
  KEY `volunteer_id` (`volunteer_id`),
  KEY `assignment_id` (`assignment_id`),
  KEY `ix_event_invitations_event_id` (`event_id`),
  CONSTRAINT `event_invitations_ibfk_1` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`),
  CONSTRAINT `event_invitations_ibfk_2` FOREIGN KEY (`volunteer_id`) REFERENCES `users` (`id`),
  CONSTRAINT `event_invitations_ibfk_3` FOREIGN KEY (`assignment_id`) REFERENCES `assignments` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `event_invitations`
--

LOCK TABLES `event_invitations` WRITE;
/*!40000 ALTER TABLE `event_invitations` DISABLE KEYS */;
INSERT INTO `event_invitations` VALUES (1,2,9,1,'Food Distribution',1,'bcdfc8463d5993396cdf0d06602c99fd094ed855f6cf575733a12357b7c044cf','Sent','2026-12-01 08:43:31','Sent','2026-12-01 00:43:27',NULL,69,'{\"components\": {\"availability\": 100.0, \"experience\": 100.0, \"skill\": 60.0, \"verified_evidence\": 0.0}, \"weights\": {\"availability\": 0.2, \"experience\": 0.25, \"skill\": 0.4, \"verified_evidence\": 0.15}}','2026-12-01 00:43:31',NULL,2,NULL,NULL,'w9BNnvL8y1i1OFEbuVeJis-Hph-Rr-8S'),(2,2,12,2,'General volunteer',2,'9a20ff5784a45acfd7c41e8e8bdc3366d18aff1624831474530ee14d5c8c05e7','Sent','2026-12-01 19:18:26','Sent','2026-12-01 11:18:20',NULL,32.5,'{\"components\": {\"availability\": 100.0, \"experience\": 50.0, \"skill\": 0.0, \"verified_evidence\": 0.0}, \"weights\": {\"availability\": 0.2, \"experience\": 0.25, \"skill\": 0.4, \"verified_evidence\": 0.15}}','2026-12-01 11:18:26',NULL,1,NULL,NULL,'AYmSb8BRdCXCQlHZXczi8ryIZmwHLMHI');
/*!40000 ALTER TABLE `event_invitations` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `event_qr_tokens`
--

DROP TABLE IF EXISTS `event_qr_tokens`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `event_qr_tokens` (
  `id` int NOT NULL AUTO_INCREMENT,
  `event_id` int NOT NULL,
  `token_hash` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `expires_at` datetime NOT NULL,
  `created_at` datetime NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `token_hash` (`token_hash`),
  KEY `ix_event_qr_tokens_event_id` (`event_id`),
  CONSTRAINT `event_qr_tokens_ibfk_1` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `event_qr_tokens`
--

LOCK TABLES `event_qr_tokens` WRITE;
/*!40000 ALTER TABLE `event_qr_tokens` DISABLE KEYS */;
INSERT INTO `event_qr_tokens` VALUES (1,2,'e45b6e9122c8a27a72a4a5859e651900b12e0f22e77ef8ebac64d4e0790da570','2026-12-17 10:30:00','2026-11-30 23:39:49'),(2,2,'69d6a33ba7e0af52d6652e5a3ebb7934c374e8a7e4f5febb56b5b9030bc216fa','2026-12-17 10:30:00','2026-12-01 11:20:25');
/*!40000 ALTER TABLE `event_qr_tokens` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `event_tasks`
--

DROP TABLE IF EXISTS `event_tasks`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `event_tasks` (
  `id` int NOT NULL AUTO_INCREMENT,
  `event_id` int NOT NULL,
  `name` varchar(150) COLLATE utf8mb4_unicode_ci NOT NULL,
  `required_skill` varchar(100) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `positions` int NOT NULL,
  `is_active` tinyint(1) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_event_tasks_event_id` (`event_id`),
  CONSTRAINT `event_tasks_ibfk_1` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=5 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `event_tasks`
--

LOCK TABLES `event_tasks` WRITE;
/*!40000 ALTER TABLE `event_tasks` DISABLE KEYS */;
INSERT INTO `event_tasks` VALUES (1,2,'Food Packet Preparation','Food Packing',3,1),(2,2,'Food Distribution','Communication',4,1),(3,2,'Event Setup and Organization','Organization',2,1),(4,2,'Transportation Assistance','Transportation',1,1);
/*!40000 ALTER TABLE `event_tasks` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `events`
--

DROP TABLE IF EXISTS `events`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `events` (
  `id` int NOT NULL AUTO_INCREMENT,
  `title` varchar(150) COLLATE utf8mb4_unicode_ci NOT NULL,
  `description` text COLLATE utf8mb4_unicode_ci,
  `date` datetime DEFAULT NULL,
  `location` varchar(200) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `organizer_id` int NOT NULL,
  `start_time` datetime DEFAULT NULL,
  `end_time` datetime DEFAULT NULL,
  `required_skills` text COLLATE utf8mb4_unicode_ci,
  `volunteer_count` int NOT NULL DEFAULT '0',
  `status` varchar(20) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'Active',
  `volunteers_filled_at` datetime DEFAULT NULL,
  `filled_notification_sent_at` datetime DEFAULT NULL,
  `backup_notification_sent_at` datetime DEFAULT NULL,
  `gps_latitude` decimal(10,7) DEFAULT NULL,
  `gps_longitude` decimal(10,7) DEFAULT NULL,
  `attendance_radius_m` int DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `organizer_id` (`organizer_id`),
  CONSTRAINT `events_ibfk_1` FOREIGN KEY (`organizer_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `events`
--

LOCK TABLES `events` WRITE;
/*!40000 ALTER TABLE `events` DISABLE KEYS */;
INSERT INTO `events` VALUES (1,'Food Distribution Drive','Distribute food packets to underprivileged families in the local community. Volunteers will help with food packing, distribution, crowd management and coordination.','2026-11-28 10:30:00','Government School Ground, JP Nagar, Bengaluru',7,'2026-11-28 08:30:00','2026-11-28 04:30:00','Communication\r\nTeamwork\r\nFood Distribution\r\nEvent Management\r\nTime Management',15,'Active',NULL,NULL,'2026-11-30 23:58:04',NULL,NULL,NULL),(2,'Community Food Distribution Drive','Youth Welfare Association is organizing a community food distribution drive to support underprivileged families. Volunteers will help prepare food packets, organize supplies, distribute food to beneficiaries, and maintain cleanliness. Join us to make a positive difference in our community.','2026-12-15 08:30:00','Bengaluru, Karnataka ',8,'2026-12-15 09:30:00','2026-12-15 10:30:00','Communication, Teamwork, Food Packing, Organization, Transportation',30,'Active',NULL,NULL,'2026-11-30 23:58:09',NULL,NULL,NULL);
/*!40000 ALTER TABLE `events` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `organizer_profiles`
--

DROP TABLE IF EXISTS `organizer_profiles`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `organizer_profiles` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `organization_name` varchar(150) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `organization_description` text COLLATE utf8mb4_unicode_ci,
  `contact_information` varchar(200) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `organizer_profiles_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=5 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `organizer_profiles`
--

LOCK TABLES `organizer_profiles` WRITE;
/*!40000 ALTER TABLE `organizer_profiles` DISABLE KEYS */;
INSERT INTO `organizer_profiles` VALUES (1,3,NULL,NULL,NULL),(2,6,NULL,NULL,NULL),(3,7,NULL,NULL,NULL),(4,8,'Youth Welfare Association','Youth Welfare Association is a community-based organization dedicated to supporting social welfare, community development, and youth empowerment. We organize volunteer activities, awareness campaigns, educational programs, and community service events to encourage young people to contribute positively to society. Our goal is to bring volunteers together to help people in need and create a better, stronger, and more inclusive community.','');
/*!40000 ALTER TABLE `organizer_profiles` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `photo_verifications`
--

DROP TABLE IF EXISTS `photo_verifications`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `photo_verifications` (
  `id` int NOT NULL AUTO_INCREMENT,
  `event_id` int NOT NULL,
  `volunteer_id` int NOT NULL,
  `live_photo_path` varchar(255) COLLATE utf8mb4_unicode_ci NOT NULL,
  `status` varchar(20) COLLATE utf8mb4_unicode_ci NOT NULL,
  `reviewed_by` int DEFAULT NULL,
  `reviewed_at` datetime DEFAULT NULL,
  `created_at` datetime NOT NULL,
  PRIMARY KEY (`id`),
  KEY `volunteer_id` (`volunteer_id`),
  KEY `reviewed_by` (`reviewed_by`),
  KEY `ix_photo_verifications_event_id` (`event_id`),
  CONSTRAINT `photo_verifications_ibfk_1` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`),
  CONSTRAINT `photo_verifications_ibfk_2` FOREIGN KEY (`volunteer_id`) REFERENCES `users` (`id`),
  CONSTRAINT `photo_verifications_ibfk_3` FOREIGN KEY (`reviewed_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `photo_verifications`
--

LOCK TABLES `photo_verifications` WRITE;
/*!40000 ALTER TABLE `photo_verifications` DISABLE KEYS */;
/*!40000 ALTER TABLE `photo_verifications` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `platform_settings`
--

DROP TABLE IF EXISTS `platform_settings`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `platform_settings` (
  `id` int NOT NULL AUTO_INCREMENT,
  `platform_name` varchar(100) COLLATE utf8mb4_unicode_ci NOT NULL,
  `support_email` varchar(120) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `contact_phone` varchar(30) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `about_text` text COLLATE utf8mb4_unicode_ci,
  `updated_by` int DEFAULT NULL,
  `updated_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `updated_by` (`updated_by`),
  CONSTRAINT `platform_settings_ibfk_1` FOREIGN KEY (`updated_by`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `platform_settings`
--

LOCK TABLES `platform_settings` WRITE;
/*!40000 ALTER TABLE `platform_settings` DISABLE KEYS */;
/*!40000 ALTER TABLE `platform_settings` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `users`
--

DROP TABLE IF EXISTS `users`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `users` (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(100) COLLATE utf8mb4_unicode_ci NOT NULL,
  `email` varchar(120) COLLATE utf8mb4_unicode_ci NOT NULL,
  `phone` varchar(20) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `password_hash` varchar(256) COLLATE utf8mb4_unicode_ci NOT NULL,
  `role` varchar(20) COLLATE utf8mb4_unicode_ci NOT NULL,
  `is_active` tinyint(1) NOT NULL DEFAULT '1',
  `created_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `email` (`email`)
) ENGINE=InnoDB AUTO_INCREMENT=13 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `users`
--

LOCK TABLES `users` WRITE;
/*!40000 ALTER TABLE `users` DISABLE KEYS */;
INSERT INTO `users` VALUES (1,'Admin','admin@admin.com',NULL,'scrypt:32768:8:1$8mCTRymHy70FLMMW$43e427a94e9a18917006e7004bfc521c8e80d448bbe4f5a702f7c55d22f597fe2e6b24a14f4700a265ff5795769e7081546c5357aeb460f364f6be604f617ab9','Admin',1,'2026-11-10 15:40:05'),(2,'John Updated','john@test.com','5551234567','scrypt:32768:8:1$dgSg31IuzUvcTNWU$545a4aa8ca4d195895dcf602ce0d394cee1f36b558c253765e48c327aac8e3382783f03b927b07c0eef7e1ed4fe87c0d13db3ed00371ad62d7b82a3513532c3f','Volunteer',0,'2026-11-10 16:57:36'),(3,'Jane Organizer','jane@test.com','9876543210','scrypt:32768:8:1$YzMTmwTpPoVdHTmR$3eec2254596e69a166469076f88a32c81a4b6d0b77b2ee471020940c831434aefb2146f5f3e3715ab5358513145410297fa5fec5bfc4570782ea1ea9cf461846','Organizer',1,'2026-11-10 16:58:22'),(4,'Real Volunteer','realvol@test.com','1111111111','scrypt:32768:8:1$3FNEmkpPho2zRi6u$ede68615370e4c8283bfb5de173ded0cee06b26c619758f8f6fbcec413d856336dc75bf4c810d405cc98ee2b4a6c7185c67600beab00013bf03a0fa63a75ee58','Volunteer',1,'2026-11-10 17:21:47'),(5,'vinay','vinayviju1336@gmail.com','9591621336','scrypt:32768:8:1$9mRMoZRjlNrsqVDC$072f2e09a9b919adcfb3d38ecec51bb44fcd4bc507297bd8c8466945f82f8a5f3ee854bb94a247a609dab41e2e953c2ad97fa909e7759865a3ccb608a9a76e6a','Volunteer',1,'2026-11-10 17:56:46'),(6,'Rao Bahadur Dharmapravartha Gubbi Thotadappa Charities','rbdgtc@yahoo.com','9902281936','scrypt:32768:8:1$NgObowyFgFpluDTh$d97ccd5bdbd530b539b84b8e306500b62789d245eba40d8f9d5a6504b17382bd4e481594e4394d5e241eb47ce84265438e50830006d6e746d6eddd88e7d52768','Organizer',1,'2026-11-10 18:01:56'),(7,'Pavan kumar','pavankumar12@gmail.com','9686317661','scrypt:32768:8:1$Q1fbxN5yZ0Mqg25q$1c48f6edf012272487386f84cac82dde92fe433c805b3ef2710a9a2d81cc4154cf8c6fbdf7ba102a8f8a81ea970162580cfbbe96ce1c60eefbc27c037b1829d3','Organizer',1,'2026-11-12 14:10:05'),(8,'chethan jm','chethanmanohara720@gmail.com','8095076785','scrypt:32768:8:1$7UVvv9RXcCf0GYlL$688df53cf4d4b61919496e57548aee7b573185f1bbbf91cfe3cbda64074fea3741ac83e139bb96cca2ba0770f0e9c9a5ecf8b38b2c67ba0452ce5f6ef9033049','Organizer',1,'2026-11-30 16:44:11'),(9,'Arjun Kumar','rvit25bis407.rvitm@rvei.edu.in','9591621336','scrypt:32768:8:1$q2bmKhEUnWHGvPoZ$6a149665570fd38a6cae12ee66d1253da229987dd8cb3c7bf7d076502186c1ad540572c760a8ffb35aa1995f1c478642db246bc555209f50d535a9f48f8c483c','Volunteer',1,'2026-11-30 16:49:33'),(10,'Ananya Rao','vv1982501@gmail.com','9591621336','scrypt:32768:8:1$yxX3OgJroJkppWzK$6546fad5b0581f272ff9eb32e403667fd0401a9778df6e134f22967bac454d211d24fd1d83ea6442c0b69a5bbd88361321ccc5646e082286ad95d7ed3d030840','Volunteer',1,'2026-11-30 18:00:04'),(11,'shantalig','sntsnt414@gmail.com','6360511784','scrypt:32768:8:1$qJLZlb4AXTukyE59$d03fd1e1091054f9b1168dfd12dacf2150e49dfd8d0a7bb8ef5560c3fe1551f0d34bb6be33523193c7da98291d25fd8a162cae3504e11b3082868f2106238c2b','Volunteer',1,'2026-12-01 05:29:17'),(12,'ishwar','aashokypattanad@gmail.com','8095850399','scrypt:32768:8:1$XieaIObJ3QICKmiD$ed788c74fb1bea6fcf3c8eb643b72350ccbe4d81a4afc512661d1d0aa32a9295bbd93eeed5d03719903d214c6626d392f3d7b6f9d4187c87b832947e05fe94aa','Volunteer',1,'2026-12-01 05:45:21');
/*!40000 ALTER TABLE `users` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `volunteer_photos`
--

DROP TABLE IF EXISTS `volunteer_photos`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `volunteer_photos` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `photo_path` varchar(255) COLLATE utf8mb4_unicode_ci NOT NULL,
  `verification_consent` tinyint(1) NOT NULL,
  `updated_at` datetime NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `user_id` (`user_id`),
  CONSTRAINT `volunteer_photos_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `volunteer_photos`
--

LOCK TABLES `volunteer_photos` WRITE;
/*!40000 ALTER TABLE `volunteer_photos` DISABLE KEYS */;
/*!40000 ALTER TABLE `volunteer_photos` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `volunteer_profiles`
--

DROP TABLE IF EXISTS `volunteer_profiles`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `volunteer_profiles` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `address` varchar(200) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `skills` text COLLATE utf8mb4_unicode_ci,
  `experience` text COLLATE utf8mb4_unicode_ci,
  `availability` varchar(100) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `volunteer_profiles_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=8 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `volunteer_profiles`
--

LOCK TABLES `volunteer_profiles` WRITE;
/*!40000 ALTER TABLE `volunteer_profiles` DISABLE KEYS */;
INSERT INTO `volunteer_profiles` VALUES (1,2,'123 Main St','Python,SQL','2 years','Weekends'),(2,4,NULL,NULL,NULL,NULL),(3,5,'','','',''),(4,9,NULL,'Communication, Teamwork, Food Packing, Event Management','Participated in college NSS activities and community service programs. Experienced in teamwork, event organization, and helping community members.','Weekends, Saturday and Sunday, Flexible'),(5,10,NULL,'Event management, communication','2 years','Weekends'),(6,11,NULL,'Leadership and Team Management\r\n- Event Planning and Coordination\r\n- Communication and Public Relations\r\n- Teaching and Mentoring\r\n- First Aid and Basic Healthcare\r\n- Food Distribution and Community Service\r\n- Fundraising and Donation Management','Beginner, Intermediate, Experienced, Expert\r\n- Previous volunteering experience: Yes / No\r\n- Total volunteering experience in years','weekends'),(7,12,NULL,'team management','fresher','Weekends, Saturday and Sunday, Flexible');
/*!40000 ALTER TABLE `volunteer_profiles` ENABLE KEYS */;
UNLOCK TABLES;

--
-- Table structure for table `volunteer_qr_tokens`
--

DROP TABLE IF EXISTS `volunteer_qr_tokens`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `volunteer_qr_tokens` (
  `id` int NOT NULL AUTO_INCREMENT,
  `volunteer_id` int NOT NULL,
  `token_hash` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `expires_at` datetime NOT NULL,
  `created_at` datetime NOT NULL,
  `revoked_at` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `token_hash` (`token_hash`),
  KEY `ix_volunteer_qr_tokens_volunteer_id` (`volunteer_id`),
  CONSTRAINT `volunteer_qr_tokens_ibfk_1` FOREIGN KEY (`volunteer_id`) REFERENCES `users` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping data for table `volunteer_qr_tokens`
--

LOCK TABLES `volunteer_qr_tokens` WRITE;
/*!40000 ALTER TABLE `volunteer_qr_tokens` DISABLE KEYS */;
/*!40000 ALTER TABLE `volunteer_qr_tokens` ENABLE KEYS */;
UNLOCK TABLES;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

-- Dump completed on 2026-12-08 21:12:56
