from flask import Blueprint, request, jsonify, current_app
chat_bp = Blueprint("chat", __name__)
MAX_QUESTION_LENGTH = 2000
@chat_bp.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "error": "A valid JSON object is required"
        }), 400
    question = data.get("question")
    if not isinstance(question, str) or not question.strip():
        return jsonify({
            "success": False,
            "error": "Question must be a non-empty string"
        }), 400
    question = question.strip()
    if len(question) > MAX_QUESTION_LENGTH:
        return jsonify({
            "success": False,
            "error": "Question must not exceed 2000 characters"
        }), 400
    try:
        from backend.ChatBot.rag_service import answer_question
        result = answer_question(
            question,
            k=4,
            deduplicate=True
        )
        return jsonify({
            "success": True,
            "question": result["question"],
            "answer": result["answer"],
            "sources": result["sources"],
            "citations": result.get("citations", {}),
            "configuration": result["configuration"]
        }), 200
    except Exception:
        current_app.logger.exception("Ava RAG request failed")
        return jsonify({
            "success": False,
            "error": "Unable to generate an answer. Please try again later."
        }), 500
