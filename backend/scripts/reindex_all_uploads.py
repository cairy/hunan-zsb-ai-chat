import asyncio
import os
import sys
import uuid

# 设置项目根目录到 PYTHONPATH
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(CURRENT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from config.env import load_env_file
from services.knowledge.documents_admin import DocumentManagementService
from services.knowledge.service import KnowledgeService
from services.infra.database import get_db_session, create_tables
from repositories.document_repo import DocumentRepository
from models.db_models import DocumentModel
from sqlmodel import select
from services.infra.factory import ProviderFactory, set_default_factory
from services.core.rag.retrieval import RetrievalService, set_retrieval_service
from services.core.rag.indexing import IndexingPipeline

async def main():
    print("=== 开始全量重建知识库索引 ===")
    
    # 0. 环境与依赖初始化
    load_env_file()
    
    # 初始化数据库表
    create_tables()
    print("数据库表初始化完成。")
    
    factory = ProviderFactory()
    set_default_factory(factory)
    
    vector_store = factory.create_vector_store()
    await vector_store.ensure_ready()
    embedding_provider = factory.create_embedding_provider()
    document_store = factory.create_document_store()
    
    retrieval_service = RetrievalService(
        vector_store=vector_store,
        embedding_provider=embedding_provider,
    )
    set_retrieval_service(retrieval_service)
    
    indexing_pipeline = IndexingPipeline(
        document_store=document_store,
        vector_store=vector_store,
        embedding_provider=embedding_provider,
    )
    
    # 1. 初始化服务
    knowledge_service = KnowledgeService(
        retrieval_service=retrieval_service,
        indexing_pipeline=indexing_pipeline,
    )
    admin_service = DocumentManagementService(knowledge_service=knowledge_service)
    
    # 2. 检查并初始化文档记录 (如果数据库为空)
    with get_db_session() as session:
        repo = DocumentRepository(session)
        count = session.exec(select(DocumentModel)).all()
        if not count:
            print("数据库为空，正在从 data/uploads 导入初始文档...")
            upload_dir = "./data/uploads"
            if os.path.exists(upload_dir):
                for filename in os.listdir(upload_dir):
                    if filename.endswith(".md"):
                        file_path = os.path.join(upload_dir, filename)
                        admin_service.create_document_record(
                            filename=filename,
                            file_path=file_path,
                            file_type="md",
                            metadata={"title": filename.replace("upload_", "").replace(".md", "").split("_")[0]}
                        )
                print("导入完成。")
            else:
                print(f"错误: 找不到上传目录 {upload_dir}")
                return

    # 3. 清空向量库并重置数据库状态
    print("正在清空向量库并重置数据库状态...")
    reset_result = await admin_service.reset_vector_store()
    print(f"重置完成，已标记 {reset_result.get('documents_marked_pending')} 个文档为待处理。")
    
    # 4. 获取待处理文档列表
    with get_db_session() as session:
        docs = session.exec(select(DocumentModel).where(DocumentModel.status == "pending")).all()
        doc_ids = [doc.document_id for doc in docs]
    
    if not doc_ids:
        print("未发现待处理文档。")
        return

    print(f"发现 {len(doc_ids)} 个待处理文档，开始重新索引...")
    
    # 5. 逐个处理文档
    success_count = 0
    for doc_id in doc_ids:
        print(f"正在处理文档: {doc_id}...")
        try:
            await admin_service.process_document(doc_id)
            # 再次查询确认状态
            status_info = admin_service.get_document_status(doc_id)
            if status_info and status_info.get("status") == "completed":
                print(f"文档 {doc_id} 处理成功，切片数: {status_info.get('chunk_count')}")
                success_count += 1
            else:
                print(f"文档 {doc_id} 处理失败: {status_info.get('error_message')}")
        except Exception as e:
            print(f"处理文档 {doc_id} 时发生异常: {e}")
            
    print(f"=== 重建结束: 成功 {success_count}/{len(doc_ids)} ===")
    
    # 6. 打印最终统计信息
    stats = await knowledge_service.get_stats()
    print(f"最终向量库统计: {stats}")

if __name__ == "__main__":
    asyncio.run(main())
