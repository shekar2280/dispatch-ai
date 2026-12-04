export interface VoiceSimulatorModalProps {
  isOpen: boolean;
  onClose: () => void;
  orgId?: string;
}

export interface ChatTurn {
  sender: 'user' | 'ai';
  text: string;
  timestamp: string;
  isFiller?: boolean;
}
