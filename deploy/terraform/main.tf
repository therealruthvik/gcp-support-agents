terraform {
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
  backend "gcs" {
    bucket = "alert-rain-494714-v7-tf-state"
    prefix = "support-agents/terraform"
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# Artifact Registry
resource "google_artifact_registry_repository" "support_agents" {
  location      = var.region
  repository_id = "support-agents"
  format        = "DOCKER"
}

# GCS bucket for knowledge base docs
resource "google_storage_bucket" "knowledge_base" {
  name          = "${var.project_id}-support-kb"
  location      = var.region
  force_destroy = false

  uniform_bucket_level_access = true
}

# Firestore database
resource "google_firestore_database" "support" {
  name        = "(default)"
  location_id = var.region
  type        = "FIRESTORE_NATIVE"
}

# Pub/Sub escalation topic
resource "google_pubsub_topic" "escalations" {
  name = "support-escalations"
}

resource "google_pubsub_subscription" "escalations_sub" {
  name  = "support-escalations-sub"
  topic = google_pubsub_topic.escalations.name

  ack_deadline_seconds = 60
  message_retention_duration = "86400s"
}

# Service account for Cloud Run
resource "google_service_account" "support_agents" {
  account_id   = "support-agents-sa"
  display_name = "Support Agents Service Account"
}

resource "google_project_iam_member" "sa_roles" {
  for_each = toset([
    "roles/aiplatform.user",
    "roles/datastore.user",
    "roles/storage.objectViewer",
    "roles/pubsub.publisher",
  ])
  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.support_agents.email}"
}

output "artifact_registry" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/support-agents"
}

output "knowledge_base_bucket" {
  value = google_storage_bucket.knowledge_base.name
}
