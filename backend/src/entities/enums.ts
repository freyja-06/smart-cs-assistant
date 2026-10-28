export enum UserRole {
  ADMIN = 'admin',
  USER = 'user',
}

export enum ProductCategory {
  WASHING_MACHINE = 'washing_machine',
  AIR_CONDITIONER = 'air_conditioner',
  FRYER = 'fryer',
  NETWORK_DEVICE = 'network_device',
}

export enum DocType {
  MANUAL = 'manual',
  GUIDE = 'guide',
  FAQ = 'faq',
  SAFETY = 'safety',
  CATALOG = 'catalog',
  DIMENSIONS = 'dimensions',
  WARRANTY_POLICY = 'warranty_policy',
  OTHER = 'other',
}

export enum DocumentStatus {
  PENDING = 'pending',
  PROCESSING = 'processing',
  COMPLETED = 'completed',
  FAILED = 'failed',
}

export enum ConversationStatus {
  ACTIVE = 'active',
  CLOSED = 'closed',
}

export enum ChatSender {
  USER = 'user',
  ASSISTANT = 'assistant',
}

export enum TicketStatus {
  OPEN = 'open',
  IN_PROGRESS = 'in_progress',
  CLOSED = 'closed',
}

export enum TicketSender {
  ADMIN = 'admin',
  USER = 'user',
}
