"use client";

import { useMarkushChat } from "@/app/hooks/useMarkushChat";
import { InitialView } from "@/app/components/assistant/InitialView";
import { ChatView } from "@/app/components/assistant/ChatView";

export default function AssistantPage() {
    const { messages, isResponseLoading, handleChat, cancel, chatId } =
        useMarkushChat();

    if (messages.length === 0) {
        return <InitialView onSubmit={(message) => void handleChat(message)} />;
    }

    return (
        <ChatView
            chatId={chatId}
            messages={messages}
            isResponseLoading={isResponseLoading}
            handleChat={handleChat}
            cancel={cancel}
        />
    );
}
