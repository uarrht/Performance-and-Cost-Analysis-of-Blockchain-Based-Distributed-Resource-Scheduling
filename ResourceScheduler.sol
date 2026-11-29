// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @notice Small educational prototype for recording resource allocations.
/// @dev Worker capacities are abstract units; this contract does not run jobs.
contract ResourceScheduler {
    enum JobStatus { Queued, Scheduled, Completed }

    struct Worker {
        uint256 cpuCapacity;
        uint256 memoryCapacityMb;
        uint256 cpuUsed;
        uint256 memoryUsedMb;
        bool active;
    }

    struct Job {
        address submitter;
        uint256 cpuRequired;
        uint256 memoryRequiredMb;
        uint256 submittedAt;
        uint256 scheduledAt;
        uint256 finishedAt;
        uint256 workerId;
        JobStatus status;
        bool exists;
    }

    address public immutable administrator;
    Worker[] private workers;
    mapping(bytes32 => Job) private jobs;
    bytes32[] private queue;
    uint256 private queueHead;

    event WorkerRegistered(uint256 indexed workerId, uint256 cpuCapacity,
        uint256 memoryCapacityMb);
    event WorkerStatusChanged(uint256 indexed workerId, bool active);
    event JobSubmitted(bytes32 indexed jobId, address indexed submitter,
        uint256 cpuRequired, uint256 memoryRequiredMb);
    event JobScheduled(bytes32 indexed jobId, uint256 indexed workerId,
        uint256 scheduledAt);
    event JobCompleted(bytes32 indexed jobId, uint256 indexed workerId,
        uint256 finishedAt);

    error Unauthorized();
    error InvalidCapacity();
    error InvalidJob();
    error UnknownWorker();
    error JobNotScheduled();

    constructor() {
        administrator = msg.sender;
    }

    modifier onlyAdministrator() {
        if (msg.sender != administrator) revert Unauthorized();
        _;
    }

    function registerWorker(uint256 cpuCapacity, uint256 memoryCapacityMb)
        external onlyAdministrator returns (uint256 workerId)
    {
        if (cpuCapacity == 0 || memoryCapacityMb == 0) revert InvalidCapacity();
        workerId = workers.length;
        workers.push(Worker(cpuCapacity, memoryCapacityMb, 0, 0, true));
        emit WorkerRegistered(workerId, cpuCapacity, memoryCapacityMb);
        _processQueue(32);
    }

    function setWorkerActive(uint256 workerId, bool active)
        external onlyAdministrator
    {
        if (workerId >= workers.length) revert UnknownWorker();
        workers[workerId].active = active;
        emit WorkerStatusChanged(workerId, active);
        if (active) _processQueue(32);
    }

    function submitJob(bytes32 jobId, uint256 cpuRequired, uint256 memoryRequiredMb)
        external
    {
        if (jobId == bytes32(0) || jobs[jobId].exists
            || cpuRequired == 0 || memoryRequiredMb == 0
            || !_fitsAnyWorkerWhenEmpty(cpuRequired, memoryRequiredMb)) {
            revert InvalidJob();
        }

        jobs[jobId] = Job({
            submitter: msg.sender,
            cpuRequired: cpuRequired,
            memoryRequiredMb: memoryRequiredMb,
            submittedAt: block.timestamp,
            scheduledAt: 0,
            finishedAt: 0,
            workerId: 0,
            status: JobStatus.Queued,
            exists: true
        });
        queue.push(jobId);
        emit JobSubmitted(jobId, msg.sender, cpuRequired, memoryRequiredMb);
        _processQueue(32);
    }

    /// @notice Retry queued work after a worker completes a job or becomes active.
    function processQueue(uint256 maxJobs) external {
        if (maxJobs == 0 || maxJobs > 128) revert InvalidJob();
        _processQueue(maxJobs);
    }

    /// @notice Mark work complete and return its reserved capacity.
    function completeJob(bytes32 jobId) external onlyAdministrator {
        Job storage job = jobs[jobId];
        if (!job.exists || job.status != JobStatus.Scheduled) {
            revert JobNotScheduled();
        }
        Worker storage worker = workers[job.workerId];
        worker.cpuUsed -= job.cpuRequired;
        worker.memoryUsedMb -= job.memoryRequiredMb;
        job.finishedAt = block.timestamp;
        job.status = JobStatus.Completed;
        emit JobCompleted(jobId, job.workerId, job.finishedAt);
        _processQueue(32);
    }

    function workerCount() external view returns (uint256) {
        return workers.length;
    }

    function getWorker(uint256 workerId) external view returns (Worker memory) {
        if (workerId >= workers.length) revert UnknownWorker();
        return workers[workerId];
    }

    function getJob(bytes32 jobId) external view returns (Job memory) {
        if (!jobs[jobId].exists) revert InvalidJob();
        return jobs[jobId];
    }

    function queueLength() external view returns (uint256) {
        uint256 count;
        for (uint256 i = queueHead; i < queue.length; i++) {
            if (jobs[queue[i]].status == JobStatus.Queued) count++;
        }
        return count;
    }

    function _processQueue(uint256 maxJobs) private {
        uint256 processed;
        uint256 cursor = queueHead;
        while (cursor < queue.length && processed < maxJobs) {
            bytes32 jobId = queue[cursor];
            Job storage job = jobs[jobId];
            if (job.status == JobStatus.Queued) {
                (bool found, uint256 workerId) = _findWorker(job);
                if (found) {
                    Worker storage worker = workers[workerId];
                    worker.cpuUsed += job.cpuRequired;
                    worker.memoryUsedMb += job.memoryRequiredMb;
                    job.workerId = workerId;
                    job.scheduledAt = block.timestamp;
                    job.status = JobStatus.Scheduled;
                    emit JobScheduled(jobId, workerId, job.scheduledAt);
                    processed++;
                }
            }
            cursor++;
        }
        while (queueHead < queue.length
            && jobs[queue[queueHead]].status != JobStatus.Queued) queueHead++;
    }

    function _findWorker(Job storage job)
        private view returns (bool found, uint256 workerId)
    {
        for (uint256 i = 0; i < workers.length; i++) {
            Worker storage worker = workers[i];
            if (worker.active
                && worker.cpuUsed + job.cpuRequired <= worker.cpuCapacity
                && worker.memoryUsedMb + job.memoryRequiredMb <= worker.memoryCapacityMb) {
                return (true, i);
            }
        }
        return (false, 0);
    }

    function _fitsAnyWorkerWhenEmpty(uint256 cpuRequired, uint256 memoryRequiredMb)
        private view returns (bool)
    {
        for (uint256 i = 0; i < workers.length; i++) {
            Worker storage worker = workers[i];
            if (worker.active && cpuRequired <= worker.cpuCapacity
                && memoryRequiredMb <= worker.memoryCapacityMb) return true;
        }
        return false;
    }
}
