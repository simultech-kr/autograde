export interface PracticeExample {
  readonly title: string;
  readonly input: string;
  readonly output: string;
}

export interface Assignment {
  readonly id: string;
  readonly key?: string;
  readonly title: string;
  readonly courseLabel?: string;
  readonly courseKey?: string;
  readonly status?: string;
  readonly ready?: boolean;
  readonly deliveryMode?: string;
  readonly starterUrl?: string;
  readonly starterSha256?: string;
  readonly starterSizeBytes?: number;
  readonly dueAt?: string;
  readonly submissionMode?: string;
  readonly assignmentPath?: string;
  readonly environmentPackage?: string;
  readonly practiceExamples?: readonly PracticeExample[];
  readonly remotePracticeEnabled?: boolean;
  readonly repository?: AssignedRepository;
  /** Session-local upload state. A prior server summary is not this attempt's result. */
  readonly receiptCheck?: "sending" | "uncertain";
  readonly latestSubmission?: SubmissionSummary;
  readonly document?: AssignmentDocumentMetadata;
}

export interface AssignmentDocumentMetadata {
  readonly revision: number;
  readonly sha256: string;
  readonly updatedAt: string;
  readonly changeNote: string;
}

export interface AssignmentDocument extends AssignmentDocumentMetadata {
  readonly assignmentId: string;
  readonly content: string;
  readonly history: readonly AssignmentDocumentMetadata[];
}

export interface AssignedRepository {
  readonly githubRepositoryId?: number;
  readonly fullName?: string;
  readonly name?: string;
  readonly cloneUrl?: string;
  readonly sshUrl?: string;
  readonly htmlUrl?: string;
  readonly targetRef?: string;
  readonly state?: string;
  readonly ready?: boolean;
}

export interface SubmissionSummary {
  readonly id: string;
  readonly assignmentId?: string;
  readonly sourceSize?: number;
  readonly receivedAt?: string;
  readonly state: string;
  readonly gradingInterrupted?: boolean;
  readonly headSha?: string;
  readonly sourceDigest?: string;
  readonly score?: number;
  readonly maxScore?: number;
  readonly previousBest?: PreviousBestScore;
}

export interface PreviousBestScore {
  readonly submissionId: string;
  readonly receivedAt: string;
  readonly score: number;
  readonly maxScore: number;
}

export interface GradeResult {
  readonly state: string;
  readonly gradingInterrupted?: boolean;
  readonly receivedAt?: string;
  readonly headSha?: string;
  readonly sourceDigest?: string;
  readonly score?: number;
  readonly maxScore?: number;
  readonly rubric: readonly RubricItem[];
  readonly diagnostics: readonly ResultDiagnostic[];
  readonly previousBest?: PreviousBestScore;
}

export interface RubricItem {
  readonly name: string;
  readonly score?: number;
  readonly maxScore?: number;
  readonly feedback?: string;
  readonly status?: "passed" | "partial" | "failed" | "blocked";
  readonly hint?: string;
  readonly path?: string;
  readonly line?: number;
  readonly column?: number;
}

export interface ResultDiagnostic {
  readonly path?: string;
  readonly line?: number;
  readonly column?: number;
  readonly endLine?: number;
  readonly endColumn?: number;
  readonly severity?: string;
  readonly message: string;
}

export interface DeviceAuthorization {
  readonly device_code: string;
  readonly user_code: string;
  readonly verification_uri: string;
  readonly verification_uri_complete?: string;
  readonly expires_in: number;
  readonly poll_interval?: number;
  readonly interval?: number;
}

export interface TokenResponse {
  readonly access_token: string;
  readonly refresh_token: string;
  readonly expires_in: number;
  readonly token_type?: string;
}

/** Metadata returned after a claim code approves one pending device. */
export interface AssignmentClaim {
  readonly assignmentId: string;
  readonly courseKey: string;
  readonly deliveryMode: string;
  readonly acceptanceId: string;
}
