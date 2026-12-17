class ConversationNotFoundException(Exception):
    def __init__(self, conversation_id: str) -> None:
        super().__init__(f"No conversation '{conversation_id}'")
        self.conversation_id = conversation_id
