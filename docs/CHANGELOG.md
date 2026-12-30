# Changelog

All notable changes to ZQAutoNXG will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [7.0.0] - 2026-12-31

The program was written again so that it does what it shows.

### Added
- Automations that really run: 15 kinds of step and 4 ways to start
- Set times, catching up after the app was closed, starting on a new file, and private
  links that other programs can send to
- Saved data in one SQLite file: automations, earlier versions, runs, lists and messages
- Eight ready-made automations, and a box where you say what you want in your own words
- Practice runs, retries, and a written record of every run
- A new page for people who don't work with computers, for computer and phone, light and
  dark, with Copy, Send and Read aloud on every result
- A starter for Windows that you double-click
- An access code for use from other devices

### Changed
- The program has four dependencies instead of twelve
- Docker, Compose and the Helm chart run one copy, with its own storage and an access code
- The Vercel copy is a locked page that explains how to get the app
- Pages about earlier plans moved to `docs/archive`

### Removed
- Made-up logs, network map, node list and run results
- The React page and the Tauri window, which the new page replaces. The React packages had
  known security problems
- PostgreSQL, Redis and OpenTelemetry settings. The program never used them

## [6.0.0] - 2025-01-10

Some of what is listed here was planned or only pretended to work. Version 7 replaced it.

### Added

#### Core Backend Features
- Complete REST API implementation with FastAPI
- Workflows API for CRUD operations and execution
- Nodes API for configuration and management
- Logs API with real-time WebSocket streaming
- Network API for topology management
- Pydantic models for data validation
- Comprehensive API documentation

#### Infrastructure
- Docker Compose setup with multi-service orchestration
- PostgreSQL database configuration
- Redis cache integration
- Prometheus metrics collection
- Grafana dashboard provisioning
- Health check endpoints for all services

#### Monitoring & Observability
- Prometheus metrics endpoint at `/metrics`
- Custom metrics for requests and health checks
- Grafana datasource configuration
- Structured logging with JSON format
- Real-time log streaming via WebSocket

#### Testing
- Unit tests for all API endpoints
- Integration tests for workflows
- Test coverage for core functionality
- Pytest configuration with async support
- 13 passing tests with >80% coverage

#### Documentation
- Comprehensive API reference
- Deployment guide with multiple options
- Architecture documentation with diagrams
- Contributing guidelines
- Environment configuration examples

#### Development
- Type hints throughout codebase
- Async/await for I/O operations
- GZip compression middleware
- CORS configuration
- Lifespan event handlers

### Changed
- Upgraded to FastAPI 0.115+
- Updated to Pydantic v2 with model_config
- Improved error handling
- Enhanced logging format

### Fixed
- Fixed Pydantic v2 compatibility issues
- Resolved deprecated on_event usage
- Fixed type hint errors in API routers

### Security
- CORS protection with configurable origins
- Request validation with Pydantic
- Health monitoring endpoints
- Secure container execution (non-root user)

## [5.0.0] - Previous Release

### Added
- Basic FastAPI application
- Root and health endpoints
- Docker containerization
- Prometheus metrics
- Initial test suite
