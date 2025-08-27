# Copyright (c) 2017-present, Facebook, Inc.
# All rights reserved.
#
# This source code is licensed under the BSD-style license found in the
# LICENSE file in the root directory of this source tree.
from typing import List, Tuple, Union, cast

import libcst
from libcst import (
    BaseCompoundStatement,
    BaseSmallStatement,
    BaseSuite,
    CSTTransformer,
    FlattenSentinel,
    Import,
    ImportFrom,
    ImportStar,
    MaybeSentinel,
    Module,
    RemovalSentinel,
    RemoveFromParent,
    SimpleStatementLine,
)
from libcst.codemod import CodemodContext, ContextAwareTransformer
from libcst.codemod.visitors import AddImportsVisitor, GatherImportsVisitor, ImportItem
from libcst.helpers import get_absolute_module_from_package_for_import


class MoveImportsToTypeCheckingBlockVisitor(ContextAwareTransformer):
    CONTEXT_KEY = 'MoveImportsToTypeCheckingBlockVisitor'

    def __init__(self, context: CodemodContext) -> None:
        """Initialize the visitor with context."""
        super().__init__(context)

    @staticmethod
    def store_imports_in_context(context: CodemodContext,
        import_items_to_be_moved: List[ImportItem]) -> None:
        """Store imports to be moved in the context."""
        context.scratch[MoveImportsToTypeCheckingBlockVisitor.CONTEXT_KEY] = import_items_to_be_moved

    @staticmethod
    def _add_type_checking_import(source_module: Module) -> Module:
        """Add TYPE_CHECKING import from typing if not already present."""
        AddImportsVisitor.add_unused_import_by_node(
            context=None,
            node=source_module,
            module="typing",
            obj="TYPE_CHECKING"
        )
        return source_module

    def _remove_imports(self, tree: Module) -> Module:
        """Remove the imports that will be moved to TYPE_CHECKING block."""
        import_items_to_be_moved = self.context.scratch.get(
            MoveImportsToTypeCheckingBlockVisitor.CONTEXT_KEY, []
        )
        if not import_items_to_be_moved:
            return tree
        
        transformer = RemoveImportsTransformer(import_items_to_be_moved)
        return tree.visit(transformer)

    def _get_import_module(self) -> Module:
        """Create a module containing the imports to be moved."""
        import_items_to_be_moved = self.context.scratch.get(
            MoveImportsToTypeCheckingBlockVisitor.CONTEXT_KEY, []
        )
        
        # Create a simple module with just a pass statement as placeholder
        placeholder_module = libcst.parse_statement("pass").body[0]
        temp_module = Module(body=[SimpleStatementLine(body=[placeholder_module])])
        
        # Add all the imports to move
        for import_item in import_items_to_be_moved:
            AddImportsVisitor.add_unused_import_by_node(
                context=None,
                node=temp_module,
                module=import_item.module_name,
                obj=import_item.obj_name,
                asname=import_item.alias
            )
        
        return temp_module

    @staticmethod
    def _replace_pass_with_imports(placeholder_module: Module,
        import_module: Module) -> Module:
        """Replace pass statements with actual import statements."""
        # Filter out pass statements and replace with imports
        new_body = []
        for stmt in import_module.body:
            if isinstance(stmt, SimpleStatementLine):
                # Check if this is a pass statement
                if len(stmt.body) == 1 and hasattr(stmt.body[0], 'value') and stmt.body[0].value is None:
                    # This is likely a pass statement, skip it
                    continue
            new_body.append(stmt)
        
        return import_module.with_changes(body=new_body)

    def _split_module(self, module: Module) -> Tuple[List[Union[
        SimpleStatementLine, BaseCompoundStatement]], List[Union[
        SimpleStatementLine, BaseCompoundStatement]]]:
        """Split module into imports and non-imports."""
        imports = []
        non_imports = []
        
        for stmt in module.body:
            if isinstance(stmt, SimpleStatementLine):
                # Check if any statement in the line is an import
                has_import = any(
                    isinstance(s, (Import, ImportFrom)) for s in stmt.body
                )
                if has_import:
                    imports.append(stmt)
                else:
                    non_imports.append(stmt)
            else:
                non_imports.append(stmt)
        
        return imports, non_imports

    def _add_if_type_checking_block(self, module: Module) -> Module:
        """Add the TYPE_CHECKING conditional block with imports."""
        import_items_to_be_moved = self.context.scratch.get(
            MoveImportsToTypeCheckingBlockVisitor.CONTEXT_KEY, []
        )
        
        if not import_items_to_be_moved:
            return module
        
        # Create the TYPE_CHECKING block
        type_checking_code = """
if TYPE_CHECKING:
    pass
"""
        type_checking_block = libcst.parse_statement(type_checking_code.strip())
        
        # Get the imports module and replace pass with actual imports
        import_module = self._get_import_module()
        import_module = self._replace_pass_with_imports(import_module, import_module)
        
        # Replace the pass in the TYPE_CHECKING block with the imports
        if_stmt = type_checking_block
        if hasattr(if_stmt, 'body') and hasattr(if_stmt.body, 'body'):
            if_stmt = if_stmt.with_changes(
                body=if_stmt.body.with_changes(body=import_module.body)
            )
        
        # Split existing module
        imports, non_imports = self._split_module(module)
        
        # Combine: existing imports + TYPE_CHECKING block + non-imports
        new_body = imports + [if_stmt] + non_imports
        
        return module.with_changes(body=new_body)

    @staticmethod
    def _remove_typing_module(import_item_list: List[ImportItem]) -> List[
        ImportItem]:
        """Remove typing module imports from the list."""
        return [
            item for item in import_item_list 
            if item.module_name != "typing"
        ]

    def transform_module_impl(self, tree: Module) -> Module:
        """Main transformation method."""
        # First, add TYPE_CHECKING import if needed
        tree = self._add_type_checking_import(tree)
        
        # Remove the imports that will be moved
        tree = self._remove_imports(tree)
        
        # Add the TYPE_CHECKING block with the moved imports
        tree = self._add_if_type_checking_block(tree)
        
        return tree


class RemoveImportsTransformer(CSTTransformer):
    def __init__(
        self,
        import_items_to_be_removed: List[ImportItem],
    ) -> None:
        super().__init__()
        self.import_items_to_be_removed = import_items_to_be_removed

    def leave_Import(
        self, original_node: Import, updated_node: Import
    ) -> Union[
        BaseSmallStatement, FlattenSentinel[BaseSmallStatement], RemovalSentinel
    ]:
        names_to_keep = []
        for name in updated_node.names:
            module_name = name.evaluated_name
            found = False
            for import_item in self.import_items_to_be_removed:
                if import_item.module_name == module_name:
                    found = True
                    break
            if not found:
                names_to_keep.append(name.with_changes(comma=MaybeSentinel.DEFAULT))

        if not names_to_keep:
            return RemoveFromParent()
        else:
            return updated_node.with_changes(names=names_to_keep)

    def leave_ImportFrom(
        self, original_node: ImportFrom, updated_node: ImportFrom
    ) -> Union[
        BaseSmallStatement, FlattenSentinel[BaseSmallStatement], RemovalSentinel
    ]:
        if isinstance(updated_node.names, ImportStar):
            return updated_node

        names_to_keep = []
        module_name = get_absolute_module_from_package_for_import(None, updated_node)
        for name in updated_node.names:
            name_value = name.name.value
            found = False
            for import_item in self.import_items_to_be_removed:
                if (
                    import_item.module_name == module_name
                    and import_item.obj_name == name_value
                ):
                    found = True
                    break
            if not found:
                names_to_keep.append(name.with_changes(comma=MaybeSentinel.DEFAULT))

        if not names_to_keep:
            return RemoveFromParent()
        else:
            return updated_node.with_changes(names=names_to_keep)
