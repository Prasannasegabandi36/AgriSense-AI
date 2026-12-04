import { api } from './api/axiosInstance';
import { API_ENDPOINTS } from './api/endpoints';

export interface ChatTurn {
  role: 'user' | 'assistant';
  content: string;
}

export const aiChatService = {
  async sendMessage(message: string, previousTurns: ChatTurn[]): Promise<{ content: string }> {
    const history = previousTurns.slice(-8).map(({ role, content }) => ({
      role,
      content: content.slice(0, 4000),
    }));
    const { data } = await api.post<{ reply?: string }>(API_ENDPOINTS.aiChat.message, { message, history });
    if (typeof data?.reply !== 'string' || !data.reply.trim()) {
      throw new Error('The chat service returned no message.');
    }
    return { content: data.reply };
  },
};
